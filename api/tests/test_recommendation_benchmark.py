"""C44 benchmark correctness with authored data, never quality labels."""

import httpx
import json
import pytest
import socket
import sys
from threading import Barrier
from time import perf_counter, sleep
from uuid import uuid4

from recommendation_fixture import create_snapshot
from scripts.benchmark_recommendation import (
    default_cases, endpoint_statistics, main, peak_in_flight, percentile, prepare_cases, send, statistics, validate_response,
)
from src.config import settings
from src.services.recommendation_snapshot import load_recommendation_snapshot


@pytest.mark.parametrize('fraction,expected', [(.5, 50), (.95, 95), (.99, 99), (1, 100)])
def test_nearest_rank_and_outliers_retained(fraction, expected):
    assert percentile(list(range(100, 0, -1)), fraction) == expected
    assert percentile([], fraction) is None


def test_fast_errors_are_not_mixed_with_valid_latency():
    rows = [dict(seconds=.5, valid=True, timeout=False),
            dict(seconds=2., valid=True, timeout=False),
            dict(seconds=.001, valid=False, timeout=False),
            dict(seconds=12., valid=False, timeout=True)]
    result = statistics(rows)
    assert result['attempts'] == 4 and result['errors'] == 2 and result['timeouts'] == 1
    assert result['valid_success']['count'] == 2
    assert result['valid_success']['median'] == 1.25
    assert result['valid_success']['p95'] == 2.
    assert result['all_attempts']['max'] == 12.


def test_endpoint_percentiles_pool_raw_samples_not_case_percentiles():
    rows = [dict(scenario='large', phase='measured', seconds=.01, valid=True, timeout=False) for _ in range(99)]
    rows += [dict(scenario='large', phase='measured', seconds=10., valid=True, timeout=False),
             dict(scenario='small', phase='measured', seconds=100., valid=True, timeout=False),
             dict(scenario='small', phase='warmup', seconds=999., valid=True, timeout=False),
             dict(scenario='empty', phase='measured', seconds=.001, valid=False, timeout=True)]
    result = endpoint_statistics(rows, {'large':'recommend', 'small':'recommend', 'empty':'similar'})
    assert result['recommend']['attempts'] == 101
    assert result['recommend']['valid_success']['p95'] == .01
    assert result['recommend']['valid_success']['p99'] == 10.
    assert result['recommend']['valid_success']['max'] == 100.
    assert result['similar']['errors'] == 1 and result['similar']['timeouts'] == 1
    assert result['similar']['valid_success']['p95'] is None


def test_five_sessions_execute_overlapping_requests_not_sequential_groups(monkeypatch):
    from scripts import benchmark_recommendation as bench
    ready = Barrier(5)
    def fake_send(client, prepared, source):
        start = perf_counter()
        ready.wait(timeout=2)
        sleep(.01)
        end = perf_counter()
        return dict(seconds=end-start, client_start=start, client_end=end, valid=True, timeout=False)
    monkeypatch.setattr(bench, 'send', fake_send)
    rows = bench.phase([object() for _ in range(5)], 10, None, None)
    assert len(rows) == 10 and {r['session'] for r in rows} == set(range(5))
    assert peak_in_flight(rows) == 5


@pytest.fixture
def source(tmp_path, monkeypatch):
    create_snapshot(tmp_path)
    monkeypatch.setattr(settings, 'SNAPSHOT_ROOT', str(tmp_path/'snapshots'))
    monkeypatch.setattr(settings, 'CONTROL_ROOT', str(tmp_path/'control'))
    monkeypatch.setattr(settings, 'SMARTLIBAI_DEMO_SNAPSHOT', None)
    monkeypatch.setattr(settings, 'CLASSROOM_DEMO_SNAPSHOT', None)
    return load_recommendation_snapshot()


def test_case_generator_uses_actual_ids_and_valid_sparse_filter(source):
    cases = prepare_cases(source, default_cases(source))
    assert len(cases) == 15
    assert {len(p.seed_book_ids) for c, p, expected in cases if c['operation'] == 'recommend'} == {1, 2, 3}
    for case, payload, expected in cases:
        assert payload.snapshot_id == source.snapshot_id
        assert set(payload.seed_book_ids) <= source.eligible_ids
        assert len({source.metadata[b].work_id for b in payload.seed_book_ids}) == len(payload.seed_book_ids)
        if case['name'].endswith('fewer_than_k'):
            assert 0 < len(expected['items']) < payload.k
        if case['name'].endswith('no_candidates'):
            assert expected['status'] == 'no_candidates' and not expected['items']


@pytest.mark.parametrize('defect', ['wrong_status', 'missing_header', 'changed_result', 'wrong_snapshot'])
def test_invalid_http_result_cannot_count_as_success(source, defect):
    case, payload, expected = prepare_cases(source, default_cases(source))[-1]
    request_id = str(uuid4())
    data = dict(expected, request_id=request_id)
    headers = {'Cache-Control': 'no-store', 'X-Request-ID': request_id}
    status = 200
    if defect == 'wrong_status':
        status = 503
    elif defect == 'missing_header':
        headers.pop('Cache-Control')
    elif defect == 'changed_result':
        data['message'] = 'Unexpected response'
    else:
        data['snapshot_id'] = 'other-snapshot'
    with pytest.raises(ValueError):
        validate_response(httpx.Response(status, headers=headers), data, payload, expected, source)


def test_business_empty_response_is_success_not_server_error(source):
    case, payload, expected = prepare_cases(source, default_cases(source))[-1]
    request_id = str(uuid4())
    result = validate_response(httpx.Response(200, headers={'Cache-Control': 'no-store', 'X-Request-ID': request_id}),
                               dict(expected, request_id=request_id), payload, expected, source)
    assert result.status == 'no_candidates'


def test_server_timeout_response_is_retained_as_timeout(source):
    prepared = prepare_cases(source, default_cases(source))[0]
    with httpx.Client(base_url='http://benchmark.invalid', transport=httpx.MockTransport(
            lambda request: httpx.Response(504, json={'code': 'request_timeout'}))) as client:
        sample = send(client, prepared, source)
    assert sample['timeout'] and not sample['valid'] and sample['http_status'] == 504


def test_occupied_port_is_never_reused_or_stopped(source, tmp_path, monkeypatch):
    # Real local listener, but no Uvicorn or HTTP benchmark. It belongs to the test.
    directory = tmp_path/'snapshots'/source.snapshot_id
    with socket.socket() as existing:
        existing.bind(('127.0.0.1', 0))
        existing.listen()
        port = existing.getsockname()[1]
        output = tmp_path/'benchmark-output'
        monkeypatch.setattr(sys, 'argv', ['benchmark', '--snapshot-dir', str(directory),
            '--base-url', f'http://127.0.0.1:{port}', '--output-dir', str(output), '--start-server'])
        with pytest.raises(ValueError, match='Port already in use'):
            main()
        assert existing.getsockname()[1] == port
        report = json.loads((output/'report.json').read_text('utf-8'))
        assert 'owned_server_pid' not in report and report['source_unchanged']
