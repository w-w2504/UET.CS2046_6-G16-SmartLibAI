"""Run locked TEST retrieval and create blind annotation artifacts once."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import csv
import json
import math
import random
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from runner import read_queries, load_snapshot, digest, write_tsv, BLIND_FIELDS, TOP_K
from ai_library.bm25_search import BM25Index
from ai_library.e5_encoder import embedding_config
from src.schemas.search import SearchRequest
from src.services.query_encoder import QueryEncoderProvider, encode_query
from src.services.search import _rank_candidates

OUT = ROOT / "local-output/test-001"
SNAPSHOT = Path("D:/UET.CS2046_6-G16-SmartLibAI/data/snapshots/local-rag-scope10-rc1")
MODEL = Path("C:/Users/hoang/.cache/huggingface")
QUERY = ROOT / "queries_test_v2.tsv"

def rrf(e5, bm25):
    scores = {}
    for order in (e5, bm25):
        for rank, bid in enumerate(order, 1):
            scores[bid] = scores.get(bid, Fraction(0)) + Fraction(1, 2) / (60 + rank)
    return sorted(scores, key=lambda bid: (-scores[bid], bid))

def workbook(path, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Annotation"
    ws.append(BLIND_FIELDS)
    for row in rows:
        ws.append([row[k] for k in BLIND_FIELDS])
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="15345B")
    widths = {"A": 18,"B": 72,"C": 25,"D": 28,"E": 44,"F": 35,"G": 34,"H": 34,"I": 100}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    wb.save(path)

def main():
    lockpath = OUT / "test_lock.json"
    lock = json.loads(lockpath.read_text(encoding="utf-8"))
    if lock["query_dataset_sha256"] != digest(QUERY) or lock["snapshot_manifest_sha256"] != digest(SNAPSHOT / "manifest.json"):
        raise ValueError("TEST lock does not match inputs")
    if (OUT / "test_rankings_private.tsv").exists():
        raise FileExistsError("TEST ranking already exists")
    queries = [q for q in read_queries(QUERY) if q["split"] == "test"]
    if len(queries) != 30 or Counter(q["form"] for q in queries) != {"descriptive":15,"short":9,"filtered":6}:
        raise ValueError("TEST query composition differs")
    info, book_index, books, genres, taxonomy = load_snapshot(SNAPSHOT)
    if info["manifest_sha256"] != lock["snapshot_manifest_sha256"]:
        raise ValueError("Snapshot differs")
    import torch
    torch.set_num_threads(1)
    encoder = QueryEncoderProvider(MODEL).get(embedding_config())
    bm25 = BM25Index(books.values(), genre_codes=genres)
    rankings, blind, independent = [], [], []
    for q in queries:
        request = SearchRequest(q=q["query_text"], k=TOP_K, filters=q["filters"])
        filters = request.filters.model_dump()
        candidates = {book.book_id for book in bm25._eligible(filters)}
        if not candidates:
            # A valid filtered request can have no eligible books. Keep this
            # query in all later macro scores with nDCG and P@5 equal to zero.
            print(q["query_id"], 0, "no_candidates", flush=True)
            continue
        vector = encode_query(encoder, request.q)
        e5_hits = _rank_candidates(book_index, candidates, vector, TOP_K, math.inf)
        bm25_hits = bm25.search(request.q, k=TOP_K, filters=filters)
        orders = {"e5":[h.book_id for h in e5_hits], "bm25":[h.book_id for h in bm25_hits]}
        orders["rrf"] = rrf(orders["e5"], orders["bm25"])
        pool = sorted(set(orders["rrf"]))
        if pool != sorted(set(orders["e5"]) | set(orders["bm25"])):
            raise ValueError("Union mismatch")
        for method in ("e5", "bm25", "rrf"):
            for rank, bid in enumerate(orders[method], 1):
                rankings.append({"query_id":q["query_id"],"method":method,"rank":rank,"book_id":bid,
                                 "score":next((h.score for h in (e5_hits if method=="e5" else bm25_hits) if h.book_id==bid), "") if method!="rrf" else ""})
        current = []
        for bid in pool:
            book = books[bid]
            current.append({"query_id":q["query_id"],"query_text":request.q,"filters_json":q["filters_json"],
                            "book_id":bid,"title":book.title,"authors":"; ".join(book.authors),
                            "genres":"; ".join(taxonomy["genre"][c] for c in book.genres),
                            "topics":"; ".join(taxonomy["topic"][c] for c in book.topics),
                            "summary":book.summary,"relevance_label":"","annotator_id":"",
                            "annotated_at":"","evidence_note":""})
        blind.extend(current)
        seed = int(sha256((digest(lockpath)+q["query_id"]).encode()).hexdigest(),16)
        sample = set(random.Random(seed).sample(pool, math.ceil(.2*len(pool))))
        independent.extend(row for row in current if row["book_id"] in sample)
        print(q["query_id"], len(pool), flush=True)
    if len({(r["query_id"],r["book_id"]) for r in blind}) != len(blind):
        raise ValueError("Duplicate pool pair")
    write_tsv(OUT / "test_rankings_private.tsv", ["query_id","method","rank","book_id","score"], rankings)
    write_tsv(OUT / "test_annotation_primary.tsv", BLIND_FIELDS, blind)
    write_tsv(OUT / "test_annotation_independent.tsv", BLIND_FIELDS, independent)
    workbook(OUT / "test_annotation_primary.xlsx", blind)
    workbook(OUT / "test_annotation_independent.xlsx", independent)
    (OUT / "test_pool.sha256").write_text(digest(OUT / "test_annotation_primary.tsv")+"  test_annotation_primary.tsv\n",encoding="utf-8")
    manifest={"phase":"test_unlabeled","snapshot":info,"test_lock_sha256":digest(lockpath),
              "queries_sha256":digest(QUERY),"rankings_sha256":digest(OUT/"test_rankings_private.tsv"),
              "pool_pairs":len(blind),"independent_pairs":len(independent),"test_queries":30,"human_labels":0}
    (OUT/"run_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"pairs":len(blind),"independent":len(independent),"queries":30}))

if __name__ == "__main__":
    main()
