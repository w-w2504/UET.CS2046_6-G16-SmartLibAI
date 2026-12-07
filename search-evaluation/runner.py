"""Scope10 Search evaluation preparation. This runner has no test-ranking command."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import math
from pathlib import Path, PurePosixPath
import random
import sqlite3
import sys
from types import SimpleNamespace
from unicodedata import normalize

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "api"), str(REPO / "pipeline"), str(REPO / "pipeline" / "scripts")]

from ai_library.bm25_search import BM25Book, BM25Index, build_book_text
from ai_library.book_embeddings import book_text
from ai_library.book_index import BookIndex
from ai_library.e5_encoder import embedding_config, validate_vectors
from src.schemas.search import SearchRequest
from src.services.eligibility import eligible_book_ids

SNAPSHOT_ID = "local-rag-scope10-rc1"
TOP_K = 20
RRF_CONFIG = {"e5_weight": "2/5", "bm25_weight": "3/5", "constant": 60,
              "candidate_depth": 20, "tie_break": "book_id ascending"}
BLIND_FIELDS = ["query_id", "query_text", "filters_json", "book_id", "title", "authors",
                "genres", "topics", "summary", "relevance_label", "annotator_id",
                "annotated_at", "evidence_note"]
FILTER_FIELDS = {"authors", "genres", "has_fulltext"}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        from hashlib import file_digest
        return file_digest(stream, "sha256").hexdigest()


def read_queries(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    if len(rows) != 50 or Counter(row["split"] for row in rows) != {"dev": 20, "test": 30}:
        raise ValueError("Dataset phải có 20 dev và 30 test")
    if Counter(row["form"] for row in rows) != {"descriptive": 25, "short": 15, "filtered": 10}:
        raise ValueError("Cơ cấu dạng truy vấn khác protocol")
    ids, texts = set(), set()
    for row in rows:
        qid = row["query_id"]
        if qid in ids or not qid.startswith(f"S10-{row['split'].upper()}-"):
            raise ValueError(f"Query ID trùng hoặc sai split: {qid}")
        ids.add(qid)
        text = normalize("NFC", row["query_text"]).strip()
        if not text or text.casefold() in texts:
            raise ValueError(f"Truy vấn trống hoặc lặp: {qid}")
        texts.add(text.casefold())
        filters = json.loads(row["filters_json"])
        if not isinstance(filters, dict) or set(filters) - FILTER_FIELDS:
            raise ValueError(f"Filter kh?ng ??ng schema: {qid}")
        if any(not isinstance(x, str) or not x for x in filters.get("authors", [])):
            raise ValueError(f"T?n t?c gi? trong filter kh?ng h?p l?: {qid}")
        if any(not isinstance(x, str) or not x for x in filters.get("genres", [])):
            raise ValueError(f"M? genre trong filter kh?ng h?p l?: {qid}")
        if "has_fulltext" in filters and type(filters["has_fulltext"]) is not bool:
            raise ValueError(f"has_fulltext ph?i l? boolean: {qid}")
        request = SearchRequest(q=text, k=TOP_K, filters=filters)
        if row["form"] == "filtered" and not any(
            (request.filters or {}).model_dump().get(key) for key in ("authors", "genres", "has_fulltext")
        ):
            # False is a meaningful has_fulltext filter.
            if "has_fulltext" not in filters:
                raise ValueError(f"Query filtered thiếu bộ lọc: {qid}")
        if row["form"] != "filtered" and filters:
            raise ValueError(f"Query không filtered có bộ lọc: {qid}")
        row["query_text"] = text
        row["filters"] = filters
    old = REPO / "data/evaluation/search/search_eval_cases.csv"
    if old.is_file():
        with old.open(encoding="utf-8-sig", newline="") as stream:
            previous = {normalize("NFC", row["query_text"]).strip().casefold()
                        for row in csv.DictReader(stream)}
        overlap = previous & texts
        if overlap:
            raise ValueError(f"Câu hỏi trùng nguyên văn C30: {sorted(overlap)}")
    return rows


def load_snapshot(directory: Path):
    """Verify all release payloads and read catalog/index without a runtime lease."""
    import faiss

    directory = directory.resolve(strict=True)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (manifest["snapshot_id"] != SNAPSHOT_ID or manifest["embedding"] != embedding_config()
            or manifest["counts"]["book_count"] != 306
            or manifest["counts"]["vector_count"]["books"] != 306
            or len(manifest["files"]) != 14):
        raise ValueError("Manifest khác khóa scope10")
    payloads = {}
    for entry in manifest["files"]:
        name = entry["path"]
        relative = PurePosixPath(name)
        if (relative.is_absolute() or ".." in relative.parts or "\\" in name
                or ":" in name or str(relative) != name or name in payloads):
            raise ValueError(f"Đường dẫn payload không hợp lệ: {name}")
        target = directory / name
        if target.is_symlink() or not target.resolve().is_relative_to(directory):
            raise ValueError(f"Payload ngoài snapshot hoặc symlink: {name}")
        if target.stat().st_size != entry["size_bytes"] or digest(target) != entry["sha256"]:
            raise ValueError(f"Payload checksum không khớp: {name}")
        payloads[name] = entry["sha256"]
    with (directory / "mapping.jsonl").open(encoding="utf-8") as stream:
        mapping = [json.loads(line) for line in stream]
    book_rows = [row for row in mapping if row["index_name"] == "books"]
    if (len(book_rows) != 306 or [row["row_id"] for row in book_rows] != list(range(306))
            or len({row["object_id"] for row in book_rows}) != 306
            or any(row["snapshot_id"] != SNAPSHOT_ID for row in book_rows)):
        raise ValueError("Book mapping không khớp 306 vector")
    index = faiss.read_index(str(directory / "books.faiss"))
    if not isinstance(index, faiss.IndexFlatIP) or index.d != 384 or index.ntotal != 306:
        raise ValueError("FAISS index sai loại, chiều hoặc số vector")
    validate_vectors(index.reconstruct_n(0, 306), 306)
    uri = (directory / "catalog.sqlite").as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity failed")
        eligible = eligible_book_ids(conn, SNAPSHOT_ID)
        rows = conn.execute("SELECT * FROM books WHERE snapshot_id=? ORDER BY book_id COLLATE BINARY",
                            (SNAPSHOT_ID,)).fetchall()
        if len(rows) != 306 or len(eligible) != 306:
            raise ValueError("Corpus/eligibility không phải 306/306")
        taxonomy = {kind: {} for kind in ("genre", "topic")}
        for item in conn.execute("SELECT kind,code,label FROM taxonomy WHERE snapshot_id=?", (SNAPSHOT_ID,)):
            taxonomy[item["kind"]][item["code"]] = item["label"]
        hashes = {row["object_id"]: row["content_hash"] for row in book_rows}
        books = {}
        for row in rows:
            bid = row["book_id"]
            authors = [value[0] for value in conn.execute(
                "SELECT author_name FROM book_authors WHERE snapshot_id=? AND book_id=? ORDER BY order_no",
                (SNAPSHOT_ID, bid))]
            codes = {kind: [value[0] for value in conn.execute(
                "SELECT code FROM book_labels WHERE snapshot_id=? AND book_id=? AND kind=? ORDER BY code COLLATE BINARY",
                (SNAPSHOT_ID, bid, kind))] for kind in taxonomy}
            raw = {"title": row["title"], "authors": authors, "genres": codes["genre"],
                   "topics": codes["topic"], "summary": row["summary"]}
            representation = book_text(SimpleNamespace(**raw), taxonomy["genre"], taxonomy["topic"])
            if (bid not in hashes or sha256(representation.encode("utf-8")).hexdigest() != hashes[bid]
                    or build_book_text(raw, taxonomy["genre"], taxonomy["topic"]) != representation):
                raise ValueError(f"BM25/E5 representation khác nhau: {bid}")
            books[bid] = BM25Book(bid, row["work_id"], row["title"], tuple(authors),
                                  tuple(codes["genre"]), tuple(codes["topic"]), row["summary"],
                                  bool(row["has_fulltext"]), "approved", "", representation)
        if set(books) != set(hashes) or set(books) != eligible:
            raise ValueError("Corpus BM25, E5 và eligibility không đồng nhất")
    info = {"snapshot_id": SNAPSHOT_ID, "manifest_sha256": digest(manifest_path),
            "payload_sha256": payloads, "payloads_passed": len(payloads),
            "eligible_books": len(books), "book_embeddings": index.ntotal,
            "e5_dimension": index.d, "e5_revision": manifest["embedding"]["revision"]}
    return info, BookIndex(index, book_rows, manifest), books, set(taxonomy["genre"]), taxonomy


def write_tsv(path: Path, fields: list[str], rows: list[dict]):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def prepare_dev(args, queries, info, book_index, books, genres, taxonomy):
    from src.services.query_encoder import QueryEncoderProvider, encode_query
    from src.services.search import _rank_candidates

    approval = json.loads(args.approval.read_text(encoding="utf-8"))
    if (approval.get("decision") != "approved" or not approval.get("approved_by")
            or not approval.get("approved_at") or approval.get("queries_sha256") != digest(args.queries)
            or approval.get("manifest_sha256") != info["manifest_sha256"]):
        raise ValueError("Thiếu phê duyệt bộ câu hỏi gắn với đúng query/snapshot hash")
    if args.output.exists():
        raise FileExistsError(f"Không ghi đè thư mục kết quả: {args.output}")
    if not args.model_root.is_dir():
        raise FileNotFoundError(f"Không thấy cache model: {args.model_root}")
    import torch
    torch.set_num_threads(1)
    encoder = QueryEncoderProvider(args.model_root).get(embedding_config())
    bm25 = BM25Index(books.values(), genre_codes=genres)
    rank_rows, blind_rows, reviews = [], [], []
    seen_pairs = set()
    for query in queries:
        if query["split"] != "dev":
            continue  # Test text is validated but never passed to any ranker here.
        request = SearchRequest(q=query["query_text"], k=TOP_K, filters=query["filters"])
        filters = request.filters.model_dump()
        candidates = {book.book_id for book in bm25._eligible(filters)}
        if not candidates:
            raise ValueError(f"Dev query không có ứng viên sau lọc: {query['query_id']}")
        vector = encode_query(encoder, request.q)
        e5 = _rank_candidates(book_index, candidates, vector, TOP_K, math.inf)
        lexical = bm25.search(request.q, k=TOP_K, filters=filters)
        from evaluate_c39_rrf import fuse as p1_fuse
        fused = p1_fuse([hit.book_id for hit in e5], [hit.book_id for hit in lexical])
        if len(fused) != len(set(fused)) or not set(fused) <= candidates:
            raise ValueError("RRF pool không hợp lệ")
        for method, hits in (("e5", e5), ("bm25", lexical)):
            rank_rows.extend({"query_id": query["query_id"], "method": method,
                              "rank": rank, "book_id": hit.book_id, "score": hit.score}
                             for rank, hit in enumerate(hits, 1))
        rank_rows.extend({"query_id": query["query_id"], "method": "rrf", "rank": rank,
                          "book_id": bid, "score": ""} for rank, bid in enumerate(fused, 1))
        pool = sorted(set(fused) | {hit.book_id for hit in e5} | {hit.book_id for hit in lexical})
        if set(pool) != set(fused):
            raise ValueError("Pool không bằng hợp top-20 E5/BM25/RRF")
        def blind(bid):
            book = books[bid]
            return {"query_id": query["query_id"], "query_text": request.q,
                    "filters_json": query["filters_json"], "book_id": bid,
                    "title": book.title, "authors": "; ".join(book.authors),
                    "genres": "; ".join(taxonomy["genre"][code] for code in book.genres),
                    "topics": "; ".join(taxonomy["topic"][code] for code in book.topics),
                    "summary": book.summary, "relevance_label": "", "annotator_id": "",
                    "annotated_at": "", "evidence_note": ""}
        for bid in pool:
            pair = (query["query_id"], bid)
            if pair in seen_pairs:
                raise ValueError(f"C?p query/book b? tr?ng: {pair}")
            seen_pairs.add(pair)
        blind_rows.extend(blind(bid) for bid in pool)
        seed = int(sha256((digest(args.approval) + query["query_id"]).encode()).hexdigest(), 16)
        sample = random.Random(seed).sample(pool, math.ceil(len(pool) * 0.2))
        reviews.extend(blind(bid) for bid in sorted(sample))
    args.output.mkdir(parents=True)
    write_tsv(args.output / "dev_rankings_private.tsv",
              ["query_id", "method", "rank", "book_id", "score"], rank_rows)
    primary_path = args.output / "dev_annotation_primary.tsv"
    write_tsv(primary_path, BLIND_FIELDS, blind_rows)
    (args.output / "dev_pool.sha256").write_text(digest(primary_path) + "  dev_annotation_primary.tsv\n", encoding="utf-8")
    write_tsv(args.output / "dev_annotation_independent.tsv", BLIND_FIELDS, reviews)
    write_tsv(args.output / "dev_adjudication_template.tsv",
              ["query_id", "book_id", "primary_label", "second_label", "reason",
               "final_label", "adjudicator_id", "adjudicated_at"], [])
    (args.output / "run_manifest.json").write_text(json.dumps({
        "phase": "dev_pool_unlabeled", "snapshot": info, "queries_sha256": digest(args.queries),
        "approval_sha256": digest(args.approval), "runner_sha256": digest(Path(__file__)),
        "methods": ["e5_faiss", "bm25", "weighted_rrf"], "rrf": RRF_CONFIG,
        "dev_queries": 20, "test_queries_ranked": 0, "pool_pairs": len(blind_rows),
        "independent_review_pairs": len(reviews), "human_labels": 0,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"dev_queries": 20, "pool_pairs": len(blind_rows),
                      "independent_review_pairs": len(reviews), "test_ranked": 0}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "prepare-dev", "import-labels", "score-dev"))
    parser.add_argument("--snapshot-dir", type=Path, required=True)
    parser.add_argument("--queries", type=Path, default=Path(__file__).with_name("queries_final.tsv"))
    parser.add_argument("--model-root", type=Path)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--pool", type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    sub = parser.add_subparsers(dest="tool_mode")
    if args.mode == "import-labels":
        import_labels(args)
        return
    if args.mode == "score-dev":
        score_dev(args)
        return
    queries = read_queries(args.queries)
    info, book_index, books, genres, taxonomy = load_snapshot(args.snapshot_dir)
    if args.mode == "check":
        print(json.dumps({"snapshot": info, "query_counts": dict(Counter(q["split"] for q in queries)),
                          "forms": dict(Counter(q["form"] for q in queries)),
                          "queries_sha256": digest(args.queries), "test_ranked": 0},
                         ensure_ascii=False, indent=2))
    else:
        if not all((args.model_root, args.approval, args.output)):
            parser.error("prepare-dev requires --model-root, --approval and --output")
        prepare_dev(args, queries, info, book_index, books, genres, taxonomy)


if __name__ == "__main__":
    main()

