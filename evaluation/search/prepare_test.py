"""Prepare a blind annotation pool for the balanced SmartLibAI Search TEST."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from hashlib import sha256
import json
from math import ceil, inf
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory
from unicodedata import normalize

from ai_library.snapshot_validation import validate_snapshot_directory
from src.schemas.search import SearchRequest
from src.services.query_encoder import QueryEncoderProvider
from src.services.search import _validate_snapshot, candidate_book_ids, rank_bm25, rank_e5
from src.services.search_ranking import HYBRID_DEPTH, RRF_CONSTANT, rrf_order


QUERY_FILE = Path(__file__).with_name("queries_balanced_v3.tsv")


def read_queries(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        cases = list(csv.DictReader(stream, delimiter="\t"))
    if Counter(case["intent"] for case in cases) != {"need": 15, "title": 15}:
        raise ValueError("Expected 15 descriptive and 15 title queries")
    if Counter(case["variant"] for case in cases if case["intent"] == "title") != {
        "exact": 5, "partial": 5, "variant": 5,
    }:
        raise ValueError("Expected five cases for each title variant")
    ids = {case["query_id"] for case in cases}
    texts = {" ".join(normalize("NFC", case["query_text"]).casefold().split()) for case in cases}
    if len(ids) != len(cases) or len(texts) != len(cases) or "" in texts:
        raise ValueError("Empty or duplicate queries")
    for case in cases:
        case["filters"] = json.loads(case["filters_json"])
    filters = Counter(
        (case["intent"], field) for case in cases for field in case["filters"]
    )
    if filters != {(intent, field): 1 for intent in ("need", "title")
                   for field in ("authors", "genres", "has_fulltext")}:
        raise ValueError("Each intent requires one author, genre and full-text filter")
    return cases


def annotation_labels(directory):
    with closing(sqlite3.connect((directory / "catalog.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        names = {"genre": {}, "topic": {}}
        for kind, code, label in db.execute("SELECT kind, code, label FROM taxonomy"):
            names[kind][code] = label
        topics = defaultdict(list)
        for book_id, code in db.execute("SELECT book_id, code FROM book_labels WHERE kind='topic'"):
            topics[book_id].append(code)
    return names, topics


def write_tsv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def prepare(queries, directory, model_root, output):
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new output directory: {output}")
    queries_sha256 = sha256(queries.read_bytes()).hexdigest()
    cases = read_queries(queries)
    proof = validate_snapshot_directory(directory)
    snapshot = _validate_snapshot(directory, directory.name, classroom_demo=False, deadline=inf)
    requests = []
    for case in cases:
        qid = case["query_id"]
        request = SearchRequest(q=case["query_text"], k=HYBRID_DEPTH, filters=case["filters"])
        candidates = candidate_book_ids(snapshot, request.filters)
        ref = case["reference_book_id"]
        if ref not in candidates:
            raise ValueError(f"Reference book is ineligible: {qid} / {ref}")
        if case["variant"] == "exact" and request.q != snapshot.books[ref].title:
            raise ValueError(f"Exact title differs from catalog: {qid} / {ref}")
        requests.append((case, request, candidates))

    names, topics = annotation_labels(directory)
    get_encoder = QueryEncoderProvider(model_root).get
    rankings, pool, crosscheck, references = [], [], [], []
    for case, request, candidates in requests:
        qid, ref = case["query_id"], case["reference_book_id"]
        e5 = rank_e5(snapshot, candidates, request.q, HYBRID_DEPTH, inf, get_encoder).book_ids
        bm25 = rank_bm25(snapshot, candidates, request.q, HYBRID_DEPTH, inf, get_encoder).book_ids
        orders = {"e5": e5, "bm25": bm25, "rrf": rrf_order(e5, bm25)}
        for method, order in orders.items():
            rankings.extend(
                {"query_id": qid, "method": method, "rank": rank, "book_id": bid}
                for rank, bid in enumerate(order, 1)
            )
        # Add the reference even when both retrievers miss it.
        # The blind pool never identifies the reference or ranking.
        pool_ids = sorted(set(e5) | set(bm25) | {ref})
        random.Random(qid).shuffle(pool_ids)
        group = []
        for bid in pool_ids:
            book = snapshot.books[bid]
            group.append({
                "query_id": qid, "query_text": request.q, "filters_json": case["filters_json"],
                "book_id": bid, "title": book.title, "authors": " / ".join(book.authors),
                "genres": " / ".join(names["genre"][code] for code in book.genres),
                "topics": " / ".join(names["topic"][code] for code in topics[bid]),
                "has_fulltext": str(book.has_fulltext).lower(), "summary": book.summary,
                "relevance_label": "", "annotator_id": "", "annotated_at": "", "evidence_note": "",
            })
        pool.extend(group)
        crosscheck.extend(random.Random(f"cross:{qid}").sample(group, ceil(0.2 * len(group))))
        references.append({
            "query_id": qid, "intent": case["intent"], "reference_book_id": ref,
            "reference_title": snapshot.books[ref].title, "eligible_books": len(candidates),
        })

    if (sha256(queries.read_bytes()).hexdigest() != queries_sha256
            or sha256((directory / "manifest.json").read_bytes()).hexdigest() != proof["manifest_sha256"]):
        raise ValueError("Queries or snapshot manifest changed during preparation")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".search-test-", dir=output.parent) as scratch:
        stage = Path(scratch) / "run"
        stage.mkdir()
        write_tsv(stage / "annotation_primary.tsv", pool)
        write_tsv(stage / "annotation_crosscheck.tsv", crosscheck)
        write_tsv(stage / "rankings_private.tsv", rankings)
        write_tsv(stage / "references_private.tsv", references)
        report = {
            "queries": len(cases), "intents": dict(Counter(case["intent"] for case in cases)),
            "pool_pairs": len(pool), "crosscheck_pairs": len(crosscheck),
            "snapshot_id": snapshot.snapshot_id, "snapshot_manifest_sha256": proof["manifest_sha256"],
            "queries_sha256": queries_sha256,
            "depth": HYBRID_DEPTH, "rrf_k": RRF_CONSTANT, "rrf_weights": {"e5": 0.5, "bm25": 0.5},
            "sha256": {path.name: sha256(path.read_bytes()).hexdigest() for path in sorted(stage.iterdir())},
        }
        (stage / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        stage.rename(output)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=QUERY_FILE)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--model-root", type=Path, default=Path("models"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.queries.resolve(), args.snapshot.resolve(), args.model_root.resolve(), args.output.resolve())
