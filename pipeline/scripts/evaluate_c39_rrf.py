"""Run an internal RRF comparison without changing the served Search ranking."""

import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import json
import math
from pathlib import Path
from unicodedata import normalize

from build_c30_pool import (
    BM25Index, REPO, SNAPSHOT_ID, TOP_K, file_hash, load_faiss_ranker, load_inputs,
)
from evaluate_c39_search import LABELS, POOL, metrics, now, ordered, pair_key, read_csv, read_json, write_json


METHODS = ("e5", "bm25", "rrf")
CONFIG = {"top_k_per_method": TOP_K, "k": 60,
          "e5_weight": "2/5", "bm25_weight": "3/5", "tie_break": "book_id asc"}


def fuse(e5, bm25):
    scores = defaultdict(Fraction)
    for ranking, weight in ((e5, Fraction(2, 5)), (bm25, Fraction(3, 5))):
        for rank, book_id in enumerate(ranking, 1):
            scores[book_id] += weight / (CONFIG["k"] + rank)
    return sorted(scores, key=lambda book_id: (-scores[book_id], book_id))


def measure(orders, labels):
    if not orders or set(orders) != set(labels):
        raise ValueError("Query sets differ between rankings and labels")
    rows = {}
    for query_id, ranking in orders.items():
        grades = labels[query_id]
        if set(grades) != set(ranking["rrf"]):
            raise ValueError(f"Labels do not cover the exact pool for {query_id}")
        rows[query_id] = {
            "relevant_in_pool": sum(grade > 0 for grade in grades.values()),
            **{method: metrics([grades[book_id] for book_id in ranking[method]], list(grades.values()))
               for method in METHODS},
        }
    n = len(rows)
    averages = {
        method: {field: math.fsum(r[method][field] for r in rows.values()) / n
                 for field in ("ndcg_at_10", "precision_at_5")}
        for method in METHODS
    }
    return {"queries": n, "macro": averages, "rows": rows,
            "no_relevant_in_pool": sum(r["relevant_in_pool"] == 0 for r in rows.values())}


def hashes():
    manifest_path = POOL / "manifest.json"
    manifest = read_json(manifest_path)
    result = {path: file_hash(REPO / path)
              for path in manifest["input_sha256"] | manifest["code_sha256"]}
    if result != (manifest["input_sha256"] | manifest["code_sha256"]):
        raise ValueError("C30 source files or snapshot no longer match their hashes")
    if manifest["snapshot_id"] != SNAPSHOT_ID or manifest["pool_csv_sha256"] != file_hash(POOL / "pool.csv"):
        raise ValueError("Pool no longer matches the r8 manifest")
    result[manifest_path.relative_to(REPO).as_posix()] = file_hash(manifest_path)
    result[(POOL / "pool.csv").relative_to(REPO).as_posix()] = manifest["pool_csv_sha256"]
    for name in ("evaluate_c39_search.py", "evaluate_c39_rrf.py"):
        result[f"pipeline/scripts/{name}"] = file_hash(Path(__file__).with_name(name))
    return result


def freeze_dev(output):
    rows_by_query = defaultdict(list)
    pool = read_csv(POOL / "pool.csv", pair_key)
    for (split, query_id, _), row in pool.items():
        if split == "dev":
            rows_by_query[query_id].append(row)
    # The original test labels are not inputs to the freeze.
    orders = {}
    for query_id, rows in sorted(rows_by_query.items()):
        e5, bm25 = ([book_id for _, book_id, _ in ordered(rows, method)] for method in METHODS[:2])
        if len(e5) != TOP_K or len(bm25) != TOP_K:
            raise ValueError(f"Unexpected original dev rank lengths: {query_id}")
        orders[query_id] = {"e5": e5, "bm25": bm25, "rrf": fuse(e5, bm25)}
    labels = read_labels(LABELS / "c30_r8_relevance_labels.csv", dev_only=True)
    if len(orders) != 20 or sum(map(len, labels.values())) != 611:
        raise ValueError("Expected the 20 C30 dev queries and their 611 judgments")
    result = measure(orders, labels)
    write_json(output, {"snapshot": SNAPSHOT_ID, "config": CONFIG, "frozen_at_utc": now(),
                        "inputs_sha256": hashes(), "dev": result})
    print(json.dumps(result["macro"], ensure_ascii=False))


def read_labels(path, *, dev_only=False):
    labels = defaultdict(dict)
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if not {"query_id", "book_id", "relevance_label"} <= set(reader.fieldnames or ()):
            raise ValueError("Missing label columns")
        for row in reader:
            if dev_only and row["split"] != "dev":
                continue
            query_id, book_id, label = (row[key] for key in ("query_id", "book_id", "relevance_label"))
            if (not query_id or not book_id or label not in {"0", "1", "2"}
                    or book_id in labels[query_id]):
                raise ValueError(f"Missing, invalid or duplicate human label at CSV line {reader.line_num}")
            labels[query_id][book_id] = int(label)
    return labels


def check_lock(path):
    lock = read_json(path)
    if lock["snapshot"] != SNAPSHOT_ID or lock["config"] != CONFIG or lock["inputs_sha256"] != hashes():
        raise ValueError("Inputs or configuration differ from the frozen dev run")
    return lock


def normalized_query(value):
    return " ".join(normalize("NFC", value).casefold().split())


def read_holdout(path, data):
    from src.schemas.search import SearchRequest

    raw = read_csv(path, lambda r: r["query_id"])
    if len(raw) != 30 or set(r["query_type"] for r in raw.values()) != {"description", "short", "filtered"}:
        raise ValueError("Provide 30 new queries covering description, short and filtered")
    old_ids = {q.query_id for q in data.queries}
    seen = {normalized_query(q.query_text) for q in data.queries}
    requests = {}
    for query_id, row in sorted(raw.items()):
        query = row["query_text"].strip()
        normalized = normalized_query(query)
        filters = json.loads(row["filters_json"])
        if (not query_id or query_id in old_ids or not normalized or normalized in seen
                or row["anchor_book_id"] not in data.books or not row["source_note"].strip()
                or not isinstance(filters, dict) or bool(filters) != (row["query_type"] == "filtered")):
            raise ValueError(f"Invalid, repeated or unsupported holdout query: {query_id}")
        seen.add(normalized)
        requests[query_id] = SearchRequest(q=query, k=TOP_K, filters=filters, snapshot_id=SNAPSHOT_ID)
    return requests


def prepare(lock_path, questions, model_root, output):
    import torch

    from src.services.query_encoder import QueryEncoderProvider, encode_query

    check_lock(lock_path)
    if output.exists():
        raise FileExistsError(output)
    data = load_inputs()
    requests = read_holdout(questions, data)
    embedding = data.metadata["embedding"]
    model = model_root / "hub" / ("models--" + embedding["model_id"].replace("/", "--")) / "snapshots" / embedding["revision"]
    for name, digest in read_json(POOL / "manifest.json")["model_file_sha256"].items():
        if file_hash(model / name) != digest:
            raise ValueError(f"Model file changed: {name}")
    torch.set_num_threads(1)
    rank_e5 = load_faiss_ranker(data)
    encoder = QueryEncoderProvider(model_root).get(embedding)
    index = BM25Index(data.books.values(), genre_codes=data.genre_codes)
    orders, blind = {}, []
    for query_id, request in requests.items():
        filters = request.filters.model_dump()
        allowed = {book.book_id for book in index._eligible(filters)}
        expected = min(TOP_K, len(allowed))
        if expected == 0:
            raise ValueError(f"No eligible books for the draft filters: {query_id}")
        e5 = [hit.book_id for hit in rank_e5(allowed, encode_query(encoder, request.q))]
        bm25 = [hit.book_id for hit in index.search(request.q, k=TOP_K, filters=filters)]
        if any(len(rank) != expected or len(set(rank)) != expected or not set(rank) <= allowed for rank in (e5, bm25)):
            raise ValueError(f"Rank lists do not match the shared candidates: {query_id}")
        orders[query_id] = {"e5": e5, "bm25": bm25, "rrf": fuse(e5, bm25)}
        filter_text = json.dumps({key: value for key, value in filters.items() if value or value is False},
                                 ensure_ascii=False)
        for book_id in sorted(set(e5) | set(bm25)):
            book = data.books[book_id]
            blind.append({"query_id": query_id, "query_text": request.q, "filters_json": filter_text,
                          "book_id": book_id, "title": book.title, "authors": "; ".join(book.authors),
                          "summary": book.summary, "relevance_label": "", "reason": ""})
    output.mkdir(parents=True)
    with (output / "blind_labels.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(blind[0]))
        writer.writeheader()
        writer.writerows(blind)
    write_json(output / "private_rankings.json",
               {"snapshot": SNAPSHOT_ID, "config": CONFIG, "lock_sha256": file_hash(lock_path),
                "questions_sha256": file_hash(questions), "generated_at_utc": now(),
                "orders": orders})
    print(json.dumps({"draft_queries": len(orders), "pairs_to_label": len(blind)}))


def score_holdout(lock_path, questions, rankings_path, labels_path, output):
    check_lock(lock_path)
    ranks = read_json(rankings_path)
    if (ranks["lock_sha256"] != file_hash(lock_path) or ranks["questions_sha256"] != file_hash(questions)
            or ranks["config"] != CONFIG or ranks["snapshot"] != SNAPSHOT_ID):
        raise ValueError("Holdout questions or rankings differ from the frozen run")
    if len(ranks["orders"]) != 30:
        raise ValueError("Expected 30 fresh test queries")
    for order in ranks["orders"].values():
        if order["rrf"] != fuse(order["e5"], order["bm25"]):
            raise ValueError("Stored RRF ranking differs from the frozen formula")
    result = measure(ranks["orders"], read_labels(labels_path))
    result.update({"snapshot": SNAPSHOT_ID, "status": "experimental_holdout",
                   "label_sha256": file_hash(labels_path), "rankings_sha256": file_hash(rankings_path),
                   "lock_sha256": file_hash(lock_path),
                   "rrf_minus_bm25_ndcg_at_10": (
                       result["macro"]["rrf"]["ndcg_at_10"] - result["macro"]["bm25"]["ndcg_at_10"])})
    write_json(output, result)
    print(json.dumps(result["macro"], ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="phase", required=True)
    freeze = sub.add_parser("freeze-dev")
    freeze.add_argument("--output", type=Path, required=True)
    draft = sub.add_parser("prepare-draft")
    draft.add_argument("--output-dir", type=Path, required=True)
    draft.add_argument("--model-root", type=Path, default=REPO / "models")
    score = sub.add_parser("score-holdout")
    score.add_argument("--rankings", type=Path, required=True)
    score.add_argument("--labels", type=Path, required=True)
    score.add_argument("--confirmed-human-labels", action="store_true", required=True)
    score.add_argument("--output", type=Path, required=True)
    for command in (draft, score):
        command.add_argument("--lock", type=Path, required=True)
        command.add_argument("--questions", type=Path, required=True)
    args = parser.parse_args()
    if args.phase == "freeze-dev":
        freeze_dev(args.output)
    elif args.phase == "prepare-draft":
        prepare(args.lock, args.questions, args.model_root, args.output_dir)
    else:
        score_holdout(args.lock, args.questions, args.rankings, args.labels, args.output)


if __name__ == "__main__":
    main()
