"""C44 TCP benchmark. Reports/requests are internal; never read quality labels."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
import platform
import socket
import sqlite3
import statistics as numeric_statistics
import subprocess
import sys
from threading import Barrier
from time import perf_counter, sleep
from urllib.parse import quote, urlsplit
from uuid import uuid4

import httpx

from src.config import settings
from src.schemas.recommend import RecommendationRequest, RecommendationResponse
from src.services.recommendation_response import build_response
from src.services.recommendation_faiss import FaissBookScorer
from src.services.recommendation_snapshot import load_recommendation_snapshot


def percentile(values, fraction):
    """Nearest rank: sorted[ceil(p*n)-1], no interpolation or outlier removal."""
    if not values:
        return None
    return sorted(values)[max(0, math.ceil(fraction * len(values)) - 1)]


def statistics(samples):
    valid = [r['seconds'] for r in samples if r['valid']]
    all_times = [r['seconds'] for r in samples]
    def describe(values):
        return dict(count=len(values), min=min(values) if values else None,
                    median=numeric_statistics.median(values) if values else None,
                    p95=percentile(values, .95), p99=percentile(values, .99),
                    max=max(values) if values else None)
    return dict(attempts=len(samples), errors=sum(not r['valid'] for r in samples),
                timeouts=sum(r['timeout'] for r in samples),
                valid_success=describe(valid), all_attempts=describe(all_times))


def endpoint_statistics(samples, operations):
    """Pool raw measured durations, never average case percentiles/warm-ups."""
    return {operation: statistics([row for row in samples
            if row['phase'] == 'measured' and operations[row['scenario']] == operation])
            for operation in sorted(set(operations.values()))}


def peak_in_flight(samples):
    events = [(r['client_start'], 1) for r in samples] + [(r['client_end'], -1) for r in samples]
    active = peak = 0
    for instant, change in sorted(events):
        active += change
        peak = max(peak, active)
    return peak


def artifact_hashes(directory):
    return {name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
            for name in ('catalog.sqlite', 'books.faiss', 'mapping.jsonl', 'manifest.json')}


def default_cases(source):
    seeds, works = [], set()
    for bid in sorted(source.eligible_ids):
        work = source.metadata[bid].work_id
        if work not in works:
            seeds.append(bid)
            works.add(work)
        if len(seeds) == 3:
            break
    if len(seeds) != 3:
        raise ValueError('Benchmark requires three eligible works')
    def case(name, chosen=None, operation='recommend', **extra):
        return dict(name=name, operation=operation,
                    payload=dict(seed_book_ids=chosen or seeds[:1], snapshot_id=source.snapshot_id, **extra))
    baseline = build_response(source, RecommendationRequest(seed_book_ids=seeds[:1],
                              k=10, snapshot_id=source.snapshot_id), str(uuid4()))
    if len(baseline.items) < 3:
        raise ValueError('Need at least three candidates to benchmark exclusions')
    first = source.metadata[baseline.items[0].book_id]
    filters = dict(authors=list(first.authors), genres=list(first.genres), has_fulltext=first.has_fulltext)
    # An unknown author string is a valid filter, with no matches. It is not a book ID.
    empty_author = '__benchmark_no_matching_author__'
    while any(empty_author in b.authors for b in source.metadata.values()):
        empty_author += '_'
    authors = {}
    for bid in source.eligible_ids:
        b = source.metadata[bid]
        if b.work_id != source.metadata[seeds[0]].work_id:
            for author in b.authors:
                authors.setdefault(author, set()).add(b.work_id)
    rare = sorted((len(works), author) for author, works in authors.items() if 0 < len(works) < 10)
    if not rare:
        raise ValueError('No author filter gives 1..9 works; supply --cases for a sparse filter')
    sparse = dict(authors=[rare[0][1]])
    return [case('recommend_1_seed'), case('recommend_2_seeds', seeds[:2]),
            case('recommend_3_seeds', seeds), case('recommend_k1', k=1),
            case('recommend_k10', k=10), case('recommend_filters', filters=filters),
            case('recommend_exclude_top', exclude_book_ids=[b.book_id for b in baseline.items[:5]]),
            case('recommend_fewer_than_k', k=10, filters=sparse),
            case('recommend_no_candidates', filters=dict(authors=[empty_author])),
            case('similar_default', operation='similar'), case('similar_k1', operation='similar', k=1),
            case('similar_k10', operation='similar', k=10),
            case('similar_filters', operation='similar', filters=filters),
            case('similar_fewer_than_k', operation='similar', k=10, filters=sparse),
            case('similar_no_candidates', operation='similar', filters=dict(authors=[empty_author]))]


def prepare_cases(source, cases):
    prepared = []
    if not cases or len({c['name'] for c in cases}) != len(cases):
        raise ValueError('Cases must have distinct names')
    for case in cases:
        payload = RecommendationRequest.model_validate(case['payload'])
        if payload.snapshot_id != source.snapshot_id:
            raise ValueError('All cases must pin the verified snapshot')
        if case['operation'] not in ('recommend', 'similar'):
            raise ValueError('Unknown operation')
        if case['operation'] == 'similar' and (len(payload.seed_book_ids) != 1 or payload.exclude_book_ids):
            raise ValueError('Similar requires one temporary seed and no exclude')
        expected = build_response(source, payload, str(uuid4())).model_dump(mode='json')
        expected.pop('request_id')
        if case['name'].endswith('fewer_than_k') and not 0 < len(expected['items']) < payload.k:
            raise ValueError('Few-candidate case must actually have between 1 and k-1 results; supply --cases')
        prepared.append((case, payload, expected))
    return prepared


def validate_response(response, data, payload, expected, source):
    if response.status_code != 200:
        raise ValueError('HTTP status is not 200')
    result = RecommendationResponse.model_validate(data)
    if response.headers.get('cache-control') != 'no-store' or response.headers.get('x-request-id') != result.request_id:
        raise ValueError('Cache/request-id headers differ from contract')
    actual = result.model_dump(mode='json')
    actual.pop('request_id')
    if actual != expected:
        raise ValueError('Response differs from same-snapshot functional reference')
    blocked = {source.metadata[bid].work_id for bid in payload.seed_book_ids + payload.exclude_book_ids}
    found = set()
    for item in result.items:
        if item.book_id not in source.eligible_ids or item.work_id in blocked or item.work_id in found:
            raise ValueError('Eligibility/work exclusion/deduplication failed')
        found.add(item.work_id)
    return result


def send(client, prepared, source):
    case, payload, expected = prepared
    start = perf_counter()
    code, timeout, valid, error = None, False, False, None
    try:
        if case['operation'] == 'recommend':
            response = client.post('/api/v1/recommend', json=case['payload'])
        else:
            params = [('snapshot_id', payload.snapshot_id)]
            if 'k' in case['payload']:
                params.append(('k', str(payload.k)))
            if payload.filters:
                params += [('authors', s) for s in payload.filters.authors]
                params += [('genres', s) for s in payload.filters.genres]
                if payload.filters.has_fulltext is not None:
                    params.append(('has_fulltext', str(payload.filters.has_fulltext).lower()))
            response = client.get('/api/v1/books/' + quote(payload.seed_book_ids[0], safe='') + '/similar', params=params)
        code = response.status_code
        timeout = code == 504
        data = response.json()
        elapsed = perf_counter() - start  # Full HTTP body + JSON decode; assertions are outside timing.
        validate_response(response, data, payload, expected, source)
        valid = True
    except Exception as exc:
        elapsed = locals().get('elapsed', perf_counter() - start)
        timeout = timeout or isinstance(exc, httpx.TimeoutException)
        error = type(exc).__name__  # Do not put response metadata/summary or paths in error logs.
    return dict(seconds=elapsed, http_status=code, valid=valid, timeout=timeout, error=error,
                client_start=start, client_end=start+elapsed)


def phase(clients, count, prepared, source):
    barrier = Barrier(len(clients))
    def worker(pair):
        worker_id, client = pair
        barrier.wait()
        rows = []
        for position in range(worker_id, count, len(clients)):
            rows.append(dict(sample=position, session=worker_id, **send(client, prepared, source)))
        return rows
    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        return sorted([r for batch in pool.map(worker, enumerate(clients)) for r in batch], key=lambda r: r['sample'])


def environment():
    cpu = platform.processor()
    ram = None
    if os.name == 'nt':
        import ctypes
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            cpu = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
        class Memory(ctypes.Structure):
            _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                ('total_physical', 'available_physical', 'total_pagefile', 'available_pagefile', 'total_virtual', 'available_virtual', 'extended')]
        mem = Memory()
        mem.length = ctypes.sizeof(mem)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            ram = mem.total_physical
    elif hasattr(os, 'sysconf'):
        ram = os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
        info = Path('/proc/cpuinfo')
        if info.is_file():
            cpu = next((l.split(':', 1)[1].strip() for l in info.read_text().splitlines()
                        if l.startswith('model name')), cpu)
    dependencies = {}
    for name in ('fastapi', 'starlette', 'uvicorn', 'httpx', 'numpy', 'faiss-cpu', 'torch', 'transformers', 'sentence-transformers'):
        try:
            dependencies[name] = version(name)
        except PackageNotFoundError:
            dependencies[name] = 'not installed'
    return dict(python=sys.version, interpreter=sys.executable, os=platform.platform(), cpu=cpu,
                logical_cpus=os.cpu_count(), ram_bytes=ram,
                dependencies=dependencies,
                thread_environment={n: os.getenv(n) for n in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS')})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot-dir', type=Path, required=True)
    parser.add_argument('--classroom-demo', action='store_true', help='Explicit opt-in to the existing classroom snapshot')
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--cases', type=Path, help='Previously saved requests.json; no response bodies or labels required')
    parser.add_argument('--case-names', nargs='+', help='Optional named subset; report never implies unmeasured cases ran')
    parser.add_argument('--samples', type=int, default=100)
    parser.add_argument('--warmup', type=int, default=10)
    parser.add_argument('--concurrency', type=int, default=5)
    parser.add_argument('--timeout', type=float, default=12)
    parser.add_argument('--start-server', action='store_true', help='Own a fresh one-worker Uvicorn process; stop it on exit')
    parser.add_argument('--model-root', type=Path, default=Path('models'))
    parser.add_argument('--startup-timeout', type=float, default=180)
    args = parser.parse_args()
    if args.samples < 1 or args.warmup < 0 or args.concurrency < 1 or args.timeout <= 0:
        parser.error('Counts/timeouts must be positive (warmup may be zero)')
    if args.output_dir.exists():
        parser.error('Output directory already exists; never overwrite benchmark evidence')
    args.output_dir.mkdir(parents=True)
    directory = args.snapshot_dir.resolve()
    settings.SMARTLIBAI_DEMO_SNAPSHOT = str(directory) if args.classroom_demo else None
    settings.CLASSROOM_DEMO_SNAPSHOT = None
    settings.SNAPSHOT_ROOT = str(directory.parent) if not args.classroom_demo else settings.SNAPSHOT_ROOT
    before = artifact_hashes(directory)
    started = perf_counter()
    source = load_recommendation_snapshot(directory.name)
    source_load = perf_counter() - started
    if not isinstance(source.ranker.scorer, FaissBookScorer):
        raise ValueError('A real C14 FAISS source is required')
    with sqlite3.connect((directory/'catalog.sqlite').as_uri() + '?mode=ro&immutable=1', uri=True) as conn:
        approved = {r[0] for r in conn.execute("SELECT book_id FROM sources WHERE snapshot_id=? GROUP BY book_id HAVING COUNT(DISTINCT CASE WHEN rights_status='approved' AND content_type IN ('metadata','summary') THEN content_type END)=2", (source.snapshot_id,))}
    if approved != source.eligible_ids:
        raise ValueError('Independent SQL eligibility differs from source')
    cases = json.loads(args.cases.read_text('utf-8')) if args.cases else default_cases(source)
    if args.case_names:
        if not set(args.case_names) <= {c['name'] for c in cases}:
            raise ValueError('Selected case does not exist')
        cases = [c for c in cases if c['name'] in args.case_names]
    prepared = prepare_cases(source, cases)
    (args.output_dir / 'requests.json').write_text(json.dumps(cases, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report = dict(format_version=1, transport='real_http_tcp', environment=environment(),
                  snapshot_id=source.snapshot_id, catalog_books=len(source.books),
                  catalog_works=len({b.work_id for b in source.metadata.values()}), eligible_books=len(source.eligible_ids),
                  backend='FAISS IndexFlatIP', model=json.loads((directory/'manifest.json').read_text('utf-8'))['embedding'],
                  source_hashes_before=before, configuration=vars(args) | {'snapshot_dir': str(directory)},
                  percentile='nearest rank: ceil(p*n)-1; median averages middle pair; no outlier removal',
                  source_reference_load_seconds=source_load, uvicorn_workers=1 if args.start_server else 'external: verify deployment',
                  cold_measurement='Fresh application process, not OS/disk-cache cold; includes startup and readiness probes',
                  response_reference_hashes={c['name']: hashlib.sha256(json.dumps(expected, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                                             for c, payload, expected in prepared},
                  scenarios=[], server_owned=args.start_server, server_stopped=False)
    process = None
    try:
        with ExitStack() as stack:
            if args.start_server:
                url = urlsplit(args.base_url)
                if url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost') or not url.port or url.path not in ('', '/'):
                    raise ValueError('--start-server requires an explicit HTTP localhost port and no base path')
                with socket.socket() as probe:
                    if probe.connect_ex((url.hostname, url.port)) == 0:
                        raise ValueError('Port already in use; do not reuse or stop someone else\'s server')
                env = dict(os.environ, PYTHONPATH='api;pipeline' if os.name == 'nt' else 'api:pipeline',
                           SMARTLIBAI_DEMO_SNAPSHOT=str(directory) if args.classroom_demo else '', CLASSROOM_DEMO_SNAPSHOT='',
                           MODEL_ROOT=str(args.model_root.resolve()), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
                command = [sys.executable, '-B', '-m', 'uvicorn', 'src.main:app', '--host', url.hostname,
                           '--port', str(url.port), '--workers', '1', '--no-access-log']
                report['server_command'] = command
                log = stack.enter_context((args.output_dir/'uvicorn.log').open('w', encoding='utf-8'))
                started = perf_counter()
                process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                report['owned_server_pid'] = process.pid
            else:
                started = perf_counter()
            ready = stack.enter_context(httpx.Client(base_url=args.base_url, timeout=3, trust_env=False))
            deadline = started + args.startup_timeout
            probes = []
            while True:
                try:
                    response = ready.get('/api/v1/health')
                    health = response.json()
                    probes.append(dict(status=response.status_code, catalog_ready=health.get('catalog_ready'),
                                       search_ready=health.get('search_ready'), recommend_ready=health.get('recommend_ready')))
                    if response.status_code == 200 and health.get('recommend_ready') and health.get('snapshot_id') == source.snapshot_id:
                        report['health'] = health
                        break
                except httpx.HTTPError:
                    probes.append(dict(status='not_reachable'))
                if perf_counter() > deadline or (process is not None and process.poll() is not None):
                    raise RuntimeError('Readiness did not succeed; see owned server log')
                sleep(.25)
            report['startup_to_ready_seconds'] = perf_counter() - started
            report['readiness_probes'] = probes
            clients = [stack.enter_context(httpx.Client(base_url=args.base_url, timeout=args.timeout, trust_env=False,
                       limits=httpx.Limits(max_connections=1, max_keepalive_connections=1))) for _ in range(args.concurrency)]
            all_samples = []
            for item in prepared:
                name = item[0]['name']
                warm = phase(clients, args.warmup, item, source)
                measured = phase(clients, args.samples, item, source)
                for label, rows in [('warmup', warm), ('measured', measured)]:
                    all_samples += [dict(scenario=name, phase=label, **row) for row in rows]
                report['scenarios'].append(dict(name=name, operation=item[0]['operation'],
                    expected_items=len(item[2]['items']), expected_status=item[2]['status'],
                    measured_peak_in_flight=peak_in_flight(measured),
                    warmup=statistics(warm), measured=statistics(measured)))
                print(json.dumps(dict(name=name, **statistics(measured)), ensure_ascii=True), flush=True)
            with (args.output_dir/'samples.csv').open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(all_samples[0]))
                writer.writeheader()
                writer.writerows(all_samples)
            report['endpoint_statistics'] = endpoint_statistics(all_samples,
                {case['name']: case['operation'] for case in cases})
            report['latency_goal_passed'] = all(c['measured']['errors'] == 0 and c['warmup']['errors'] == 0
                and c['measured']['valid_success']['p95'] <= 1 for c in report['scenarios'])
            report['n01_reference_load_conditions'] = dict(catalog_books_300=len(source.books) == 300,
                eligible_books_300=len(source.eligible_ids) == 300, sessions=args.concurrency,
                measured_per_case=args.samples, warmup_per_case=args.warmup)
            # SPEC does not disambiguate total/eligible or per-session counts.
            # Do not certify an acceptance load without the group's protocol.
            report['n01_load_conditions_met'] = None
            report['n01_protocol_status'] = 'pending_group_counting_rules; diagnostic_only'
    except Exception as exc:
        report['failure'] = type(exc).__name__ + ': ' + str(exc)
        raise
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            report['server_stopped'] = process.poll() is not None
        report['source_hashes_after'] = artifact_hashes(directory)
        report['source_unchanged'] = report['source_hashes_after'] == before
        (args.output_dir/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
    if not report['source_unchanged'] or not report['latency_goal_passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
