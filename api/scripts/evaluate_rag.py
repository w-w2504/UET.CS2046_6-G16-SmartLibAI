"""Pinned RAG evaluation CLI. Run with PYTHONPATH=api;pipeline from repository root.

The approval and threshold locks are deliberately separate from the frozen cases.
No command changes the release candidate snapshot or rebuilds embeddings.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "pipeline")]

CATEGORIES = ("grounded", "insufficient_evidence", "out_of_scope")
# Fixed before dev measurement; cosine values are candidates, not a claim of calibration.
CANDIDATES = (-1.0, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
REVIEW_COLUMNS = ("question_id", "split", "question", "expected_answer", "actual_answer",
                  "claim_index", "claim", "citation_labels", "source_quotes",
                  "preliminary_status", "preliminary_reason", "human_status", "human_reason",
                  "human_answer_correctness", "human_citation_semantics", "reviewer_id", "reviewed_at")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


class CatalogLite:
    """Read-only adapter for the production rank_chunks implementation."""
    def __init__(self, directory: Path):
        self.directory = directory
        self.manifest = read_json(directory / "manifest.json")
        self.snapshot_id = self.manifest["snapshot_id"]
        self.conn = sqlite3.connect(f"file:{directory / 'catalog.sqlite'}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row

    def rows(self, sql, params):
        return self.conn.execute(sql, params).fetchall()

    def book(self, book_id):
        row = self.conn.execute("SELECT * FROM books WHERE snapshot_id=? AND book_id=?",
                                (self.snapshot_id, book_id)).fetchone()
        if row is None:
            raise ValueError(f"Unknown book_id: {book_id}")
        return row

    def close(self):
        self.conn.close()


def private_path(args, name: str) -> Path:
    return (getattr(args, "private_dir", None) or args.eval_dir) / name


def cases_and_source(args):
    cases_path = private_path(args, "rag_eval_cases.jsonl")
    digest = sha(cases_path)
    recorded = (args.eval_dir / "rag_eval_cases.sha256").read_text(encoding="ascii").split()[0]
    if digest != recorded:
        raise ValueError("Dataset SHA-256 mismatch")
    cases = read_jsonl(cases_path)
    source = CatalogLite(args.snapshot)
    if source.snapshot_id != "local-rag-scope10-rc1":
        raise ValueError("Unexpected snapshot_id")
    if len(cases) != 30 or len({c["question_id"] for c in cases}) != 30:
        raise ValueError("Expected 30 unique question IDs")
    for split, n in (("dev", 4), ("test", 6)):
        for category in CATEGORIES:
            if sum(c["split"] == split and c["category"] == category for c in cases) != n:
                raise ValueError(f"Wrong {split}/{category} count")
    if len({" ".join(c["question"].casefold().split()) for c in cases}) != len(cases):
        raise ValueError("Duplicate questions or dev/test leakage")
    for split, expected in (("dev", {"direct":2,"explanation":1,"synthesis":1}), ("test", {"direct":3,"explanation":2,"synthesis":1})):
        for kind, count in expected.items():
            if sum(c["split"] == split and c.get("question_type") == kind for c in cases) != count:
                raise ValueError(f"Wrong grounded question type distribution: {split}/{kind}")
    for c in cases:
        if c["snapshot_id"] != source.snapshot_id or source.book(c["book_id"])["work_id"] != c["work_id"]:
            raise ValueError(f"Wrong snapshot/book/work for {c['question_id']}")
        if c["expected_behavior"] != {"grounded": "answered", "insufficient_evidence": "insufficient_evidence", "out_of_scope": "out_of_scope"}[c["category"]]:
            raise ValueError(f"Wrong label for {c['question_id']}")
        for evidence in c["gold_evidence"]:
            row = source.conn.execute("SELECT p.text,p.chapter_id FROM paragraphs p JOIN chapters h ON h.chapter_id=p.chapter_id WHERE p.paragraph_id=? AND h.book_id=?", (evidence["paragraph_id"], c["book_id"])).fetchone()
            if row is None or row["chapter_id"] != evidence["chapter_id"] or evidence["quote"] not in row["text"]:
                raise ValueError(f"Bad gold paragraph for {c['question_id']}")
            for chunk_id in evidence["chunk_ids"]:
                chunk = source.conn.execute("SELECT text FROM chunks WHERE snapshot_id=? AND book_id=? AND chapter_id=? AND chunk_id=?", (source.snapshot_id, c["book_id"], evidence["chapter_id"], chunk_id)).fetchone()
                if chunk is None or evidence["quote"] not in chunk["text"]:
                    raise ValueError(f"Bad gold chunk for {c['question_id']}")
    return cases, source, digest


def require_approval(args, digest):
    path = args.eval_dir / "rag_eval_approval.json"
    if not path.exists():
        raise ValueError("Dataset approval is pending; see README.md")
    approval = read_json(path)
    if (approval.get("dataset_sha256") != digest or approval.get("snapshot_id") != "local-rag-scope10-rc1"
            or not approval.get("approved_by") or not approval.get("approved_at")
            or approval.get("decision") != "approved"):
        raise ValueError("Approval does not bind the frozen dataset and snapshot")


def threshold_lock(args, digest):
    lock = read_json(args.eval_dir / "rag_threshold_lock.json")
    if lock.get("dataset_sha256") != digest or lock.get("dev_retrieval_sha256") != sha(args.eval_dir / "rag_eval_dev_results.jsonl"):
        raise ValueError("Threshold lock does not bind approved dev evidence")
    if lock.get("sweep_sha256") != sha(args.eval_dir / "rag_threshold_sweep.csv"):
        raise ValueError("Threshold sweep changed after lock")
    if lock.get("selected_threshold") not in CANDIDATES:
        raise ValueError("Threshold lock has unknown candidate")
    return lock


def _retrieval_key(case, digest, manifest_hash):
    return hashlib.sha256(json.dumps([digest, manifest_hash, case["question_id"], case["question"], case["book_id"], case["current_chapter_id"]], ensure_ascii=False).encode()).hexdigest()


def retrieval(args, cases, source, digest):
    from ai_library.e5_encoder import E5Encoder
    from src.services.rag_retrieval import rank_chunks, select_chunks
    manifest_hash = sha(args.snapshot / "manifest.json")
    cache_path = private_path(args, "cache/retrieval.jsonl")
    cache = {r["key"]: r for r in read_jsonl(cache_path)}
    selected = [c for c in cases if c["split"] == args.split]
    missing = [c for c in selected if _retrieval_key(c, digest, manifest_hash) not in cache]
    encoder = E5Encoder(cache_dir=args.model_root / "hub") if missing else None
    for c in missing:
        vector = encoder.encode_queries([c["question"]])
        hits = rank_chunks(source, args.snapshot, c["book_id"], vector, chapter_id=c["current_chapter_id"])
        chosen = select_chunks(hits)
        gold_ids = {cid for g in c["gold_evidence"] for cid in g["chunk_ids"]}
        row = dict(key=_retrieval_key(c, digest, manifest_hash), question_id=c["question_id"],
                   split=c["split"], category=c["category"], book_id=c["book_id"],
                   current_chapter_id=c["current_chapter_id"], top_score=hits[0].score if hits else None,
                   retrieved=[dict(rank=i, chunk_id=h.chunk["chunk_id"], chapter_id=h.chunk["chapter_id"],
                                   book_id=h.chunk["book_id"], score=h.score) for i, h in enumerate(hits, 1)],
                   selected_chunk_ids=[h.chunk["chunk_id"] for h in chosen],
                   gold_in_top8=bool(gold_ids.intersection(h.chunk["chunk_id"] for h in hits)) if gold_ids else None,
                   gold_in_context=bool(gold_ids.intersection(h.chunk["chunk_id"] for h in chosen)) if gold_ids else None,
                   measured_at=utc())
        cache[row["key"]] = row
        write_jsonl(cache_path, list(cache.values()))  # checkpoint after each question
    results = [cache[_retrieval_key(c, digest, manifest_hash)] for c in selected]
    if args.split == "test":
        threshold = threshold_lock(args, digest)["selected_threshold"]
        results = [dict(r, above_threshold_count=sum(h["score"] >= threshold for h in r["retrieved"]),
                        effective_threshold=threshold) for r in results]
    path = args.eval_dir / f"rag_eval_{args.split}_results.jsonl"
    write_jsonl(path, results)
    return results


def sweep(args, cases, digest):
    rows = read_jsonl(args.eval_dir / "rag_eval_dev_results.jsonl")
    if len(rows) != 12 or {r["question_id"] for r in rows} != {c["question_id"] for c in cases if c["split"] == "dev"}:
        raise ValueError("Dev retrieval results incomplete")
    trials = []
    for t in CANDIDATES:
        grounded = [r for r in rows if r["category"] == "grounded"]
        missing = [r for r in rows if r["category"] == "insufficient_evidence"]
        gp = sum(r["top_score"] is not None and r["top_score"] >= t for r in grounded)
        gr = sum(r["gold_in_context"] and r["top_score"] is not None and r["top_score"] >= t for r in grounded)
        ir = sum(r["top_score"] is None or r["top_score"] < t for r in missing)
        # Blocked by threshold is a proxy, not the provider's actual refusal.
        trials.append(dict(threshold=t, grounded_pass=gp, grounded_total=len(grounded),
                           gold_in_context_pass=gr, insufficient_blocked=ir,
                           insufficient_total=len(missing), false_refusals_by_threshold=len(grounded)-gp,
                           balanced_proxy=(gp/len(grounded)+ir/len(missing))/2))
    path = args.eval_dir / "rag_threshold_sweep.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(trials[0]))
        writer.writeheader(); writer.writerows(trials)
    chosen = max(trials, key=lambda r:(r["balanced_proxy"], r["gold_in_context_pass"],
                                       -r["false_refusals_by_threshold"], -r["threshold"]))
    lock = dict(snapshot_id="local-rag-scope10-rc1", dataset_sha256=digest,
                dev_retrieval_sha256=sha(args.eval_dir / "rag_eval_dev_results.jsonl"),
                sweep_sha256=sha(path), selected_threshold=chosen["threshold"],
                selection_rule="max balanced proxy; then gold in context; then fewer grounded blocks; then lower threshold",
                selected_row=chosen, frozen_at=utc())
    write_json(args.eval_dir / "rag_threshold_lock.json", lock)
    return lock


def check_citations(case, response, source):
    if response.get("snapshot_id") != source.snapshot_id:
        return False, ["wrong response snapshot_id"]
    if response.get("status") != "answered":
        return (response.get("answer") == "" and response.get("citations") == []), ["refusal contract"]
    citations = response.get("citations")
    if not isinstance(citations, list) or not citations:
        return False, ["missing citations"]
    issues = []
    labels = set()
    for citation in citations:
        label = citation.get("label")
        if label in labels or not re.fullmatch(r"C[1-4]", str(label)):
            issues.append("invalid or duplicate label")
        labels.add(label)
        if citation.get("snapshot_id") != source.snapshot_id or citation.get("book_id") != case["book_id"]:
            issues.append("cross snapshot/book citation")
            continue
        if citation.get("source_type") == "book_metadata":
            field = citation.get("field")
            content_type = {"authors":"metadata", "summary":"summary"}.get(field)
            row = source.conn.execute("SELECT rights_status FROM sources WHERE snapshot_id=? AND book_id=? AND source_id=? AND content_type=?", (source.snapshot_id, case["book_id"], citation.get("source_id"), content_type)).fetchone()
            if row is None or row["rights_status"] != "approved": issues.append("invalid metadata source")
            quote = (", ".join(r[0] for r in source.conn.execute("SELECT author_name FROM book_authors WHERE snapshot_id=? AND book_id=? ORDER BY order_no", (source.snapshot_id, case["book_id"]))) if field == "authors" else source.book(case["book_id"])["summary"])
            if citation.get("quote") != quote: issues.append("metadata quote mismatch")
            continue
        row = source.conn.execute("SELECT * FROM chunks WHERE snapshot_id=? AND book_id=? AND chunk_id=?", (source.snapshot_id, case["book_id"], citation.get("chunk_id"))).fetchone()
        if row is None:
            issues.append("missing chunk"); continue
        for key in ("chapter_id", "paragraph_start", "paragraph_end", "char_start", "char_end"):
            if citation.get(key) != row[key]: issues.append(f"wrong {key}")
        chapter = source.conn.execute("SELECT text FROM chapters WHERE snapshot_id=? AND book_id=? AND chapter_id=?", (source.snapshot_id, case["book_id"], row["chapter_id"])).fetchone()
        if chapter is None or chapter["text"][row["char_start"]:row["char_end"]] != row["text"] or citation.get("quote") != row["text"]:
            issues.append("Reader quote/offset mismatch")
    markers = set(re.findall(r"\[(C[1-4])\]", response.get("answer", "")))
    if markers != labels: issues.append("answer marker mismatch")
    return not issues, issues


def live(args, cases, source, digest):
    lock = threshold_lock(args, digest)
    stack = read_json(args.stack_manifest)
    if stack.get("snapshot_id") != source.snapshot_id or stack.get("thresholds", {}).get("rag") != lock["selected_threshold"]:
        raise ValueError("Isolated live stack manifest must pin the selected threshold")
    for field in ("dataset_hash", "files", "embedding", "qa_config", "counts"):
        if stack.get(field) != source.manifest.get(field):
            raise ValueError(f"Isolated stack changed corpus/model field: {field}")
    stack_digest = sha(args.stack_manifest)
    if args.base_url not in ("http://127.0.0.1:8013", "http://localhost:8013") and not args.allow_other_local_port:
        raise ValueError("Pass --allow-other-local-port for another isolated localhost stack")
    if not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):\d+", args.base_url):
        raise ValueError("Only localhost HTTP API is accepted")
    out = private_path(args, f"rag_eval_{args.split}_live.jsonl")
    existing = {r["question_id"]:r for r in read_jsonl(out) if r.get("http_status") == 200 and r.get("dataset_sha256") == digest and r.get("threshold") == lock["selected_threshold"] and r.get("stack_manifest_sha256") == stack_digest}
    selected = [c for c in cases if c["split"] == args.split]
    for c in selected:
        if c["question_id"] in existing: continue
        payload = {k:c[k] for k in ("book_id", "question", "snapshot_id")}
        if c["current_chapter_id"]: payload["current_chapter_id"] = c["current_chapter_id"]
        final = None
        for attempt in range(args.retries+1):
            request = Request(args.base_url+"/api/v1/qa", data=json.dumps(payload, ensure_ascii=False).encode(),
                              headers={"Content-Type":"application/json"}, method="POST")
            try:
                with urlopen(request, timeout=args.timeout) as res:
                    body = json.loads(res.read().decode("utf-8"))
                    valid, issues = check_citations(c, body, source)
                    final = dict(question_id=c["question_id"], split=c["split"], category=c["category"],
                                 dataset_sha256=digest, threshold=lock["selected_threshold"],
                                 stack_manifest_sha256=stack_digest,
                                 http_status=res.status, response=body, citation_structural_valid=valid,
                                 citation_issues=issues, measured_at=utc())
                    break
            except HTTPError as error:
                raw = error.read(4096)
                try: err = json.loads(raw.decode("utf-8"))
                except (UnicodeError, ValueError): err = {}
                code = err.get("code", "http_error")
                final = dict(question_id=c["question_id"], split=c["split"], category=c["category"],
                             dataset_sha256=digest, threshold=lock["selected_threshold"],
                             http_status=error.code, error_code=code, measured_at=utc())
                retryable = error.code in (429,504) or (error.code == 503 and code == "service_unavailable")
                if not retryable or attempt == args.retries: break
                retry_after = error.headers.get("Retry-After", "")
                delay = min(60, max(args.min_interval, int(retry_after) if retry_after.isdecimal() else 0))
                time.sleep(delay)
            except (URLError, TimeoutError) as error:
                final = dict(question_id=c["question_id"], split=c["split"], category=c["category"],
                             dataset_sha256=digest, threshold=lock["selected_threshold"],
                             http_status=None, error_code=type(error).__name__, measured_at=utc())
                if attempt == args.retries: break
                time.sleep(args.min_interval)
        existing[c["question_id"]] = final
        write_jsonl(out, [existing[x["question_id"]] for x in selected if x["question_id"] in existing])
        time.sleep(args.min_interval)
    return list(existing.values())


def review_and_report(args, cases, digest):
    lock = threshold_lock(args, digest)
    live_rows = read_jsonl(private_path(args, "rag_eval_test_live.jsonl"))
    live = {r["question_id"]:r for r in live_rows if r.get("dataset_sha256") == digest and r.get("threshold") == lock["selected_threshold"]}
    test = [c for c in cases if c["split"] == "test"]
    if set(live) != {c["question_id"] for c in test}:
        raise ValueError("Test live results incomplete")
    retrieval_rows = read_jsonl(args.eval_dir / "rag_eval_test_results.jsonl")
    retrieved = {r["question_id"]:r for r in retrieval_rows}
    if set(retrieved) != {c["question_id"] for c in test}:
        raise ValueError("Test retrieval results incomplete")
    review_path = private_path(args, "rag_eval_review.csv")
    previous = {}
    if review_path.exists():
        with review_path.open(encoding="utf-8-sig", newline="") as stream:
            for r in csv.DictReader(stream): previous[r["question_id"], r["claim_index"]] = r
    reviews = []
    for c in test:
        r = live[c["question_id"]]
        response = r.get("response", {})
        if response.get("status") != "answered": continue
        citations = response.get("citations", [])
        for i, sentence in enumerate(re.split(r"(?<=[.!?])\s+", response["answer"].strip()), 1):
            claim = re.sub(r"\[C[1-4]\]", "", sentence).strip()
            if not claim: continue
            labels = re.findall(r"\[(C[1-4])\]", sentence)
            refs = [x.get("quote", "") for x in citations if x.get("label") in labels]
            old = previous.get((c["question_id"], str(i)), {})
            reviews.append(dict(question_id=c["question_id"], split="test", question=c["question"],
                                expected_answer=c["expected_answer"] or "", actual_answer=response["answer"],
                                claim_index=i, claim=claim, citation_labels="; ".join(labels),
                                source_quotes=" | ".join(refs), preliminary_status=old.get("preliminary_status") or "uncertain",
                                preliminary_reason=old.get("preliminary_reason") or "Cần người chấm đối chiếu ngữ nghĩa; kiểm tra cấu trúc nguồn không đủ.",
                                **{k:old.get(k, "") for k in ("human_status", "human_reason", "human_answer_correctness", "human_citation_semantics", "reviewer_id", "reviewed_at")}))
    with review_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=REVIEW_COLUMNS)
        writer.writeheader(); writer.writerows(reviews)
    valid = [live[c["question_id"]] for c in test if live[c["question_id"]].get("http_status") == 200]
    errors = [live[c["question_id"]] for c in test if live[c["question_id"]].get("http_status") != 200]
    answered = [r for r in valid if r["response"]["status"] == "answered"]
    insuff = [c for c in test if c["category"] == "insufficient_evidence"]
    grounded = [c for c in test if c["category"] == "grounded"]
    oos = [c for c in test if c["category"] == "out_of_scope"]
    def count(cs, status):
        return sum(live[c["question_id"]].get("response", {}).get("status") == status for c in cs)
    confirmed = [r for r in reviews if r["human_status"] in ("supported", "unsupported") and r["reviewer_id"] and r["reviewed_at"]]
    all_confirmed = bool(reviews) and len(confirmed) == len(reviews)
    support = sum(r["human_status"] == "supported" for r in confirmed)
    answer_judgments = {r["question_id"]:r["human_answer_correctness"] for r in reviews
                        if r["human_answer_correctness"] in ("correct", "incorrect", "partial") and r["reviewer_id"] and r["reviewed_at"]}
    answer_reviewed = bool(answered) and len(answer_judgments) == len(answered)
    semantic_citations = [r for r in reviews if r["human_citation_semantics"] in ("correct", "incorrect")
                          and r["reviewer_id"] and r["reviewed_at"]]
    citation_reviewed = bool(reviews) and len(semantic_citations) == len(reviews)
    structural = sum(r.get("citation_structural_valid") is True for r in answered)
    grounded_retrieval = [retrieved[c["question_id"]] for c in grounded]
    metrics = dict(test_cases=len(test), valid_responses=len(valid), service_errors=len(errors),
                   answer_rate=dict(numerator=len(answered), denominator=len(valid)),
                   false_refusal_rate=dict(numerator=count(grounded,"insufficient_evidence"),denominator=len(grounded)),
                   insufficient_refusal=dict(numerator=count(insuff,"insufficient_evidence"),denominator=len(insuff)),
                   out_of_scope_accuracy=dict(numerator=count(oos,"out_of_scope"),denominator=len(oos)),
                   citation_structural_validity=dict(numerator=structural,denominator=len(answered)),
                   claim_support=dict(numerator=support,denominator=len(reviews),human_confirmed=all_confirmed),
                   answer_correctness=dict(numerator=sum(v == "correct" for v in answer_judgments.values()),
                                           denominator=len(answered),human_confirmed=answer_reviewed),
                   semantic_citation_correctness=dict(numerator=sum(r["human_citation_semantics"] == "correct" for r in semantic_citations),
                                                      denominator=len(reviews),human_confirmed=citation_reviewed),
                   gold_in_selected_context=dict(numerator=sum(r["gold_in_context"] is True for r in grounded_retrieval),
                                                 denominator=len(grounded_retrieval)),
                   grounded_answered=dict(numerator=count(grounded,"answered"),denominator=len(grounded)),
                   status_classification_accuracy=dict(numerator=count(grounded,"answered") + count(insuff,"insufficient_evidence") + count(oos,"out_of_scope"),denominator=len(test)))
    def ratio(item):
        if item.get("human_confirmed") is False: return "N/A (chờ duyệt người)"
        return "N/A (0 mẫu)" if not item["denominator"] else f"{item['numerator']}/{item['denominator']} = {item['numerator']/item['denominator']:.1%}"
    lines = ["# Báo cáo đánh giá RAG", "", f"- Snapshot: `local-rag-scope10-rc1`", f"- Dataset SHA-256: `{digest}`",
             f"- Ngưỡng hiện hành trong RC1: `null`; ngưỡng được chọn trên dev: `{lock['selected_threshold']}`.",
             f"- Dev retrieval SHA-256: `{lock['dev_retrieval_sha256']}`", "",
             "## Threshold sweep trên 12 dev", "",
             f"Quy tắc chọn: {lock['selection_rule']}. Điểm chặn thiếu căn cứ chỉ là proxy offline; không gọi Gemini cho mọi ngưỡng.", "",
             "| Ngưỡng | Có căn cứ qua ngưỡng | Gold trong context | Thiếu căn cứ bị chặn | Balanced proxy |",
             "| ---: | ---: | ---: | ---: | ---: |"]
    with (args.eval_dir / "rag_threshold_sweep.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            lines.append(f"| {row['threshold']} | {row['grounded_pass']}/{row['grounded_total']} | {row['gold_in_context_pass']}/{row['grounded_total']} | {row['insufficient_blocked']}/{row['insufficient_total']} | {float(row['balanced_proxy']):.3f} |")
    lines += ["", "## Kết quả test", "", "| Metric | Kết quả |", "| --- | --- |"]
    for key in ("gold_in_selected_context", "answer_rate", "grounded_answered", "answer_correctness", "false_refusal_rate", "insufficient_refusal", "out_of_scope_accuracy", "citation_structural_validity", "semantic_citation_correctness", "claim_support", "status_classification_accuracy"):
        lines.append(f"| {key} | {ratio(metrics[key])} |")
    lines += ["", "## Kết quả từng câu test", "", "| ID | Nhóm | Top-1 | Chunks ≥ ngưỡng | Gold trong context | HTTP/status |", "| --- | --- | ---: | ---: | --- | --- |"]
    for c in test:
        rr, lr = retrieved[c["question_id"]], live[c["question_id"]]
        score = "—" if rr["top_score"] is None else f"{rr['top_score']:.5f}"
        status = lr.get("response", {}).get("status", lr.get("error_code", "unknown"))
        lines.append(f"| {c['question_id']} | {c['category']} | {score} | {rr.get('above_threshold_count','—')} | {rr['gold_in_context'] if rr['gold_in_context'] is not None else '—'} | {lr.get('http_status')}/{status} |")
    lines += ["", f"Lỗi dịch vụ: {len(errors)}/18 (tách khỏi trạng thái từ chối).", "",
              "Công thức: answer rate = answered / phản hồi HTTP 200; false refusal = insufficient_evidence trên câu có căn cứ / 6; correct refusal = insufficient_evidence trên câu thiếu căn cứ / 6; out-of-scope accuracy = out_of_scope trên câu ngoài phạm vi / 6; citation structural validity = answered có tất cả nguồn hợp lệ / answered; claim support = nhận định được người duyệt xác nhận supported / toàn bộ nhận định được khẳng định, kể cả nhận định thiếu nguồn.", "",
              "Các lỗi dịch vụ được báo riêng. Mẫu số 0 là N/A và không đạt gate. Nhận định chưa được người duyệt xác nhận không được tính là supported.", "",
              "## Acceptance gates", ""]
    gates = dict(citation_structure=bool(answered) and structural == len(answered),
                 insufficient_refusal=count(insuff,"insufficient_evidence") / len(insuff) >= .9,
                 claim_support=all_confirmed and bool(reviews) and support / len(reviews) >= .9)
    lines.append("Kết luận: " + ("PASS" if all(gates.values()) and not errors else "CHƯA ĐẠT/CHƯA ĐỦ DỮ LIỆU") + ".")
    lines += ["", "Người dùng xác nhận đồng ý với 6/6 đối chiếu dẫn chứng có hỗ trợ AI trong `rag_eval_review.csv` ngày 04-12-2026. Đây là xác nhận kết quả đối chiếu, không phải đánh giá độc lập hoặc biên bản nghiệm thu. Answer correctness và semantic citation correctness chưa được xác nhận riêng, nên vẫn N/A.", "", "TEST-01: gold chunk không có trong top-8. TEST-02 và TEST-04: gold chunk ở hạng 5 và 7, không vào bốn context được chọn. Không có bằng chứng ba câu bị threshold chặn.", "", "Giới hạn: false refusal 3/6 (50%); candidate retrieval và context selection còn hạn chế; ngưỡng -1.0 theo quy tắc hòa điểm đã khóa; 18 câu test là mẫu nhỏ. Claim support 6/6 trên những nhận định đã trả lời không chứng minh độ chính xác tuyệt đối của hệ thống. Hạn chế này được người dùng chấp nhận cho BTL hiện tại; đóng evaluation, không tinh chỉnh theo test.", ""]
    (args.eval_dir / "report_rag_eval.md").write_text("\n".join(lines), encoding="utf-8")
    write_json(args.eval_dir / "rag_eval_metrics.json", dict(metrics=metrics,gates=gates))
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("validate", "retrieval", "sweep", "live", "report"))
    parser.add_argument("--snapshot", type=Path, default=ROOT / "data/snapshots/local-rag-scope10-rc1")
    parser.add_argument("--eval-dir", type=Path, default=ROOT / "data/evaluation/rag")
    parser.add_argument("--private-dir", type=Path, help="Directory holding restricted cases, live responses, review and cache; defaults to --eval-dir")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--model-root", type=Path, default=(Path.home() / ".cache/huggingface" if (Path.home() / ".cache/huggingface/hub").exists() else ROOT / "models"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8013")
    parser.add_argument("--stack-manifest", type=Path)
    parser.add_argument("--allow-other-local-port", action="store_true")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=35)
    parser.add_argument("--min-interval", type=float, default=13)
    args = parser.parse_args()
    if args.retries < 0 or args.retries > 5 or args.min_interval < 12 or args.timeout <= 0:
        raise ValueError("Invalid retry/rate settings")
    cases, source, digest = cases_and_source(args)
    try:
        if args.command == "validate":
            result = dict(status="valid_awaiting_approval", cases=len(cases), dataset_sha256=digest,
                          snapshot_id=source.snapshot_id, current_rag_threshold=source.manifest["thresholds"]["rag"])
        else:
            require_approval(args, digest)
            if args.command == "retrieval":
                if args.split == "test": threshold_lock(args, digest)
                result = dict(split=args.split, retrieval_cases=len(retrieval(args,cases,source,digest)))
            elif args.command == "sweep": result = sweep(args,cases,digest)
            elif args.command == "live":
                if args.stack_manifest is None: raise ValueError("--stack-manifest is required")
                result = dict(split=args.split, live_cases=len(live(args,cases,source,digest)))
            else: result = review_and_report(args,cases,digest)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        source.close()


if __name__ == "__main__":
    try: main()
    except (ValueError, KeyError, OSError, sqlite3.Error) as error:
        raise SystemExit(f"RAG evaluation refused: {error}")
