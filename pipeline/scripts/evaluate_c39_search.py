"""Calibrate Search on C30 dev and compare E5/BM25 after freezing the threshold."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform

from build_c30_pool import (
    BM25Index, REPO, SNAPSHOT_ID, TOP_K, file_hash, load_faiss_ranker, load_inputs,
)
from p3_artifacts import historical_path

POOL = REPO / "data/evaluation/search/candidate-pool-r8"
LABELS = REPO / "outputs/c30-r8-labeling-20261127"
METHODS = ("e5", "bm25")
RULE = "E5 top-1 relevance 2: fit; 0 or 1: weak"
CRITERION = "balanced accuracy, then fewer false weak warnings, then lower threshold"
SCORER = "Search _rank_candidates, FAISS IndexFlatIP float32"


def read_csv(path, key):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f"Invalid CSV header: {path}")
        rows = {}
        for row in reader:
            if None in row or None in row.values() or key(row) in rows:
                raise ValueError(f"Invalid or duplicate CSV row: {path}:{reader.line_num}")
            rows[key(row)] = row
        return rows


def pair_key(row):
    return row["split"], row["query_id"], row["book_id"]


def ordered(rows, method):
    return sorted((int(row[f"{method}_rank"]), row["book_id"], float(row[f"{method}_score"]))
                  for row in rows if row[f"{method}_rank"])


class Evaluation:
    def __init__(self):
        self.c30 = load_inputs()
        self.manifest = read_json(POOL / "manifest.json")
        m = self.manifest
        paths = (POOL / "pool.csv", POOL / "manifest.json",
                 LABELS / "c30_r8_relevance_labels.csv", LABELS / "c39_dev_query_labels.csv",
                 Path(__file__).resolve())
        self.hashes = {p.relative_to(REPO).as_posix(): file_hash(p) for p in paths}
        for name, digest in (m["input_sha256"] | m["code_sha256"]).items():
            if file_hash(historical_path(REPO, name)) != digest:
                raise ValueError(f"SHA-256 mismatch in C30 input or code: {name}. "
                                 "Use the original frozen checkout and labels to reproduce C39.")
        if (m["snapshot_id"] != SNAPSHOT_ID or m["embedding"] != self.c30.metadata["embedding"]
                or m["pool_csv_sha256"] != self.hashes[paths[0].relative_to(REPO).as_posix()]
                or m["eligible_book_count"] != len(self.c30.books) or len(self.c30.books) != 286
                or m["top_k_per_method"] != TOP_K or m["pair_count"] != 1530
                or m["query_counts"] != {"dev": 20, "test": 30}
                or m["faiss_comparison"] != {"status": "matched", "queries_compared": 50, "query_differences": []}):
            raise ValueError("Pool or manifest differs from the approved r8 comparison")
        pool, labels = read_csv(paths[0], pair_key), read_csv(paths[2], pair_key)
        if set(pool) != set(labels) or Counter(k[0] for k in pool) != {"dev": 611, "test": 919}:
            raise ValueError("Pool and labels have mismatched keys or split counts")
        if any(r["relevance_label"] not in {"0", "1", "2"} for r in labels.values()):
            raise ValueError("Relevance labels must be 0, 1 or 2")
        self.labels = {(qid, bid): int(r["relevance_label"]) for (_, qid, bid), r in labels.items()}
        self.queries = {q.query_id: q for q in self.c30.queries}
        self.rows = defaultdict(list)
        for (split, qid, _), row in pool.items():
            q = self.queries[qid]
            if (split != q.split or row["query_text"] != q.query_text
                    or json.loads(row["filters_json"]) != q.filters
                    or not any(row[f"{k}_rank"] for k in METHODS)):
                raise ValueError(f"Inconsistent pool row: {qid}/{row['book_id']}")
            self.rows[qid].append(row)
        self.index = BM25Index(self.c30.books.values(), genre_codes=self.c30.genre_codes)
        self.candidates = {qid: self.filtered(q.filters) for qid, q in self.queries.items()}
        dev_template = read_csv(paths[3], lambda r: r["query_id"])
        if set(dev_template) != set(self.ids("dev")) or set(self.rows) != set(self.queries):
            raise ValueError("Unexpected query IDs")
        manifest_runs = {row["query_id"]: row for row in m["queries"]}
        if len(m["queries"]) != len(self.queries) or set(manifest_runs) != set(self.queries):
            raise ValueError("Unexpected query IDs in C30 manifest")
        for qid, rows in self.rows.items():
            q = self.queries[qid]
            ids = self.candidates[qid]
            if not {r["book_id"] for r in rows} <= ids:
                raise ValueError(f"Pool contains an ineligible or filtered book: {qid}")
            limit = min(TOP_K, len(ids))
            expected = {"query_id": qid, "split": q.split, "eligible_after_filters": len(ids),
                        "e5_count": limit, "bm25_count": limit, "pool_count": len(rows)}
            if manifest_runs[qid] != expected:
                raise ValueError(f"C30 manifest count mismatch: {qid}")
            for method in METHODS:
                rank = ordered(rows, method)
                if (any(bool(r[f"{method}_rank"]) != bool(r[f"{method}_score"]) for r in rows)
                        or [i for i, _, _ in rank] != list(range(1, limit + 1))
                        or not all(math.isfinite(s) for _, _, s in rank)
                        or rank != sorted(rank, key=lambda hit: (-hit[2], hit[1]))):
                    raise ValueError(f"Invalid C30 ordering: {qid}/{method}")
            if q.split == "dev":
                first = self.ranking(qid, "e5")[0]
                row = dev_template[qid]
                if (row["top_e5_book_id"] != first or row["top_e5_title"] != self.c30.books[first].title
                        or row["top_e5_relevance_label"] != str(self.labels[qid, first])
                        or row["query_text"] != q.query_text or json.loads(row["filters_json"]) != q.filters):
                    raise ValueError(f"Dev annotation sheet differs from the pool: {qid}")

    def ids(self, split):
        return sorted(qid for qid, q in self.queries.items() if q.split == split)

    def filtered(self, filters):
        return {b.book_id for b in self.index._eligible(filters)}

    def ranking(self, qid, method):
        return [bid for _, bid, _ in ordered(self.rows[qid], method)]

    def dev_labels(self):
        return {qid: "fit" if self.labels[qid, self.ranking(qid, "e5")[0]] == 2 else "weak"
                for qid in self.ids("dev")}


def score_split(data, split, model_root):
    import torch
    from src.schemas.search import SearchRequest
    from src.services.query_encoder import QueryEncoderProvider, encode_query

    embedding = data.manifest["embedding"]
    model = (model_root / "hub" / ("models--" + embedding["model_id"].replace("/", "--"))
             / "snapshots" / embedding["revision"])
    for name, digest in data.manifest["model_file_sha256"].items():
        if file_hash(model / name) != digest:
            raise ValueError(f"Model cache SHA-256 mismatch: {name}")
    torch.set_num_threads(1)
    rank_e5 = load_faiss_ranker(data.c30)
    encoder = QueryEncoderProvider(model_root).get(embedding)
    scores = {}
    for qid in data.ids(split):
        q = data.queries[qid]
        request = SearchRequest(q=q.query_text, k=TOP_K, filters=q.filters, snapshot_id=SNAPSHOT_ID)
        filters = request.filters.model_dump()
        ids = data.filtered(filters)
        if ids != data.candidates[qid]:
            raise ValueError(f"Search normalization changes the filtered corpus: {qid}")
        e5 = rank_e5(ids, encode_query(encoder, request.q)) if ids else []
        bm25 = data.index.search(request.q, k=TOP_K, filters=filters)
        for method, hits in (("e5", e5), ("bm25", bm25)):
            if [h.book_id for h in hits] != data.ranking(qid, method):
                raise ValueError(f"Top-20 order differs from C30: {qid}/{method}")
            if not all(math.isfinite(h.score) for h in hits):
                raise ValueError(f"Nonfinite score: {qid}/{method}")
        scores[qid] = float(e5[0].score) if e5 else None
    return {"phase": "scored_" + split, "snapshot_id": SNAPSHOT_ID, "scorer": SCORER,
            "sha256": data.hashes, "scored_at_utc": now(), "scores": scores,
            "runtime": {"python": platform.python_version(), "os": platform.system(),
                        **{key: version(key) for key in ("numpy", "faiss-cpu", "torch", "transformers")}}}


def dev_scores(data, evidence):
    scores = evidence["scores"]
    if (evidence["phase"] != "scored_dev" or evidence["scorer"] != SCORER
            or evidence["snapshot_id"] != SNAPSHOT_ID or evidence["sha256"] != data.hashes
            or set(scores) != set(data.ids("dev")) or
            any(type(score) not in {int, float} or not -1 <= score <= 1 for score in scores.values())):
        raise ValueError("Invalid dev evidence for these inputs")
    return scores


def status(score, threshold):
    if score is None:
        return "no_candidates"
    return "weak_match" if score < threshold else "ok"


def calibrate(scores, labels):
    counts = Counter(labels.values())
    if set(scores) != set(labels) or set(counts) != {"fit", "weak"}:
        raise ValueError("Calibration requires both dev classes")
    weak, fit = counts["weak"], counts["fit"]
    if any(type(s) not in {int, float} or not -1 <= s <= 1 for s in scores.values()):
        raise ValueError("Expected finite dev scores in [-1,1]")
    unique = sorted(set(scores.values()))
    thresholds = sorted({-1.0, 1.0, *((a + b) / 2 for a, b in zip(unique, unique[1:]))})
    trials = []
    for threshold in thresholds:
        warned = {qid for qid, score in scores.items() if status(score, threshold) == "weak_match"}
        tp = sum(labels[qid] == "weak" for qid in warned)
        fp = len(warned) - tp
        tn = fit - fp
        trials.append({"threshold": threshold, "tp": tp, "fp": fp, "tn": tn, "fn": weak - tp,
                       "balanced_accuracy": (tp / weak + tn / fit) / 2})
    selected = max(trials, key=lambda r: (r["tp"] * fit + r["tn"] * weak, -r["fp"], -r["threshold"]))
    return {"rule": RULE, "criterion": CRITERION, "labels": labels, "trials": trials, "chosen": selected}


def dcg(labels):
    return math.fsum((2 ** label - 1) / math.log2(rank + 1) for rank, label in enumerate(labels[:10], 1))


def metrics(labels, pool_labels):
    ideal = dcg(sorted(pool_labels, reverse=True))
    return {"ndcg_at_10": dcg(labels) / ideal if ideal else 0.0,
            "precision_at_5": sum(label >= 1 for label in labels[:5]) / 5}


def measure(data, split, scores, threshold):
    rows = []
    for qid in data.ids(split):
        pool_labels = [data.labels[qid, row["book_id"]] for row in data.rows[qid]]
        original = ordered(data.rows[qid], "e5")
        row = {"query_id": qid, "faiss_top1": scores[qid], "numpy_top1": original[0][2] if original else None,
               "status": status(scores[qid], threshold), "relevant_in_pool": sum(v >= 1 for v in pool_labels)}
        for method in METHODS:
            order = data.ranking(qid, method)
            grades = [data.labels[qid, bid] for bid in order]
            row[method] = {**metrics(grades, pool_labels),
                           "top5": list(zip(order[:5], grades[:5])),
                           "first_relevant_rank": next((i for i, label in enumerate(grades, 1) if label >= 1), None)}
        rows.append(row)
    summary = {"queries": len(rows), "no_relevant_in_pool": sum(r["relevant_in_pool"] == 0 for r in rows),
               "statuses": dict(Counter(r["status"] for r in rows))}
    for method in METHODS:
        summary[method] = {field: math.fsum(r[method][field] for r in rows) / len(rows)
                           for field in ("ndcg_at_10", "precision_at_5")}
    return {"summary": summary, "rows": rows}


def delta(row):
    return row["e5"]["ndcg_at_10"] - row["bm25"]["ndcg_at_10"]


def report_markdown(data, frozen, results):
    fitting = frozen["calibration"]
    chosen = fitting["chosen"]
    output = [
        "# C39 — Đánh giá chất lượng Semantic Search E5 so với BM25", "",
        "## Dữ liệu và phương pháp", "",
        f"- Snapshot {SNAPSHOT_ID}. Cùng bộ lọc và cùng 286 sách đủ điều kiện.",
        "- 1.530 cặp C30 đã chấm nội bộ: 611 dev, 919 test. Bỏ qua chấm chéo độc lập theo quyết định của người phụ trách C30.",
        "- Cả E5 và BM25 được chạy lại. Thứ tự top-20 của cả hai khớp C30 ở 50/50 câu.",
        "- E5 lấy điểm FAISS float32 từ cùng hàm xếp hạng với Search API. Điểm NumPy đã lưu chỉ dùng đối chiếu độ lệch.",
        "- nDCG@10 dùng gain 2^relevance − 1, discount log2(rank+1) và IDCG từ pool đã chấm. Không có sách phù hợp trong pool thì nDCG = 0.",
        "- Precision@5 đếm nhãn 1–2 và chia 5. Giữ nguyên kết quả được trả khi Search báo weak_match.",
        "", "## Chọn ngưỡng trên dev", "",
        "- Trang duyệt quy tắc: sách E5 hạng 1 nhãn 2 → phù hợp (13 câu), nhãn 0–1 → yếu (7 câu). DEV-017 và DEV-019 có nhãn 1.",
        "- Thử hai biên -1 và 1 cùng các trung điểm giữa các điểm dev khác nhau liền kề. Tối đa hóa balanced accuracy. Nếu hòa, ưu tiên ít cảnh báo sai, sau đó chọn ngưỡng thấp hơn.",
        f"- Khóa ngưỡng **{chosen['threshold']:.17g}** lúc {frozen['frozen_at_utc']}, trước lượt test. "
        f"Balanced accuracy dev **{chosen['balanced_accuracy']:.6f}**.",
        "- TP/FN tính trên lớp yếu. FP là cảnh báo nhầm câu phù hợp. Search chỉ báo yếu khi điểm nhỏ hơn ngưỡng.",
        "", "| Ngưỡng | TP | FP | TN | FN | Balanced accuracy |", "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in fitting["trials"]:
        threshold = f"{r['threshold']:.17g}"
        if r == chosen:
            threshold = f"**{threshold}**"
        output.append(f"| {threshold} | {r['tp']} | {r['fp']} | {r['tn']} | {r['fn']} | {r['balanced_accuracy']:.6f} |")
    output += ["", "## Kết quả", "",
               "| Tập | Số câu | E5 nDCG@10 | BM25 nDCG@10 | E5 P@5 | BM25 P@5 | Không có sách phù hợp trong pool |",
               "|---|---:|---:|---:|---:|---:|---:|"]
    for split, item in results["splits"].items():
        s = item["summary"]
        output.append(f"| {split} | {s['queries']} | {s['e5']['ndcg_at_10']:.6f} | {s['bm25']['ndcg_at_10']:.6f} | "
                      f"{s['e5']['precision_at_5']:.6f} | {s['bm25']['precision_at_5']:.6f} | {s['no_relevant_in_pool']} |")
    test_mean = results["splits"]["test"]["summary"]
    verdict = "Đạt" if results["quality_pass"] else "Không đạt"
    output += ["", f"**{verdict} tiêu chí nDCG@10 trung bình trên test**. "
               f"Chênh lệch E5 − BM25: **{delta(test_mean):+.6f}**. Kết luận giới hạn ở snapshot, pool và nhãn C30."]
    for split, item in results["splits"].items():
        output += ["", f"### Kết quả từng truy vấn {split}", "",
                   "| Query | FAISS top 1 | Trạng thái | Số sách phù hợp trong pool | E5 nDCG@10 | BM25 nDCG@10 | E5 P@5 | BM25 P@5 |",
                   "|---|---:|---|---:|---:|---:|---:|---:|"]
        for r in item["rows"]:
            tag = f" ({fitting['labels'][r['query_id']]})" if split == "dev" else ""
            score = f"{r['faiss_top1']:.9f}" if r["faiss_top1"] is not None else "—"
            output.append(f"| {r['query_id']}{tag} | {score} | {r['status']} | {r['relevant_in_pool']} | "
                          f"{r['e5']['ndcg_at_10']:.6f} | {r['bm25']['ndcg_at_10']:.6f} | "
                          f"{r['e5']['precision_at_5']:.6f} | {r['bm25']['precision_at_5']:.6f} |")
        differences = [abs(r["faiss_top1"] - r["numpy_top1"]) for r in item["rows"] if r["faiss_top1"] is not None]
        output += ["", f"Trạng thái: {item['summary']['statuses']}. "
                   f"Độ lệch tuyệt đối lớn nhất giữa điểm FAISS và NumPy top 1: {max(differences, default=0):.9g}."]
    test_rows = results["splits"]["test"]["rows"]
    high = sorted((r for r in test_rows if delta(r) > 0), key=delta, reverse=True)[:2]
    low = sorted((r for r in test_rows if delta(r) < 0), key=delta)[:2]
    output += ["", "## Ví dụ trên test", ""]
    for r in high + low:
        qid = r["query_id"]
        output.append(f"- **{qid} ({delta(r):+.4f} nDCG@10).** {data.queries[qid].query_text}")
        for method in METHODS:
            hits = ", ".join(f"*{data.c30.books[bid].title}* ({label})" for bid, label in r[method]["top5"][:3])
            first = r[method]["first_relevant_rank"] or "không có trong top-20"
            output.append(f"  - {method.upper()} top 3 và nhãn: {hits}. Vị trí đầu tiên có nhãn ≥1: {first}.")
    output += ["", "## Truy vết", "",
               f"- Model {data.manifest['embedding']['model_id']} tại revision {data.manifest['embedding']['revision']}.",
               f"- Runtime: {json.dumps(results['runtime'], ensure_ascii=False)}.",
               "- Lệnh chạy được ghi trong ../reproduce.txt. JSON lưu giá trị đầy đủ và kết quả từng câu.",
               "", "| Đầu vào | SHA-256 |", "|---|---|"]
    for name, digest in (data.hashes | data.manifest["input_sha256"] | results["evidence_sha256"]).items():
        output.append(f"| {name} | {digest} |")
    return "\n".join(output) + "\n"


def freeze(data, dev_path, output):
    evidence = read_json(dev_path)
    payload = {"phase": "frozen_dev", "sha256": data.hashes, "dev_score_sha256": file_hash(dev_path),
               "frozen_at_utc": now(), "calibration": calibrate(dev_scores(data, evidence), data.dev_labels())}
    write_json(output, payload)
    print(json.dumps(payload["calibration"]["chosen"]))


def evaluate(data, dev_path, freeze_path, model_root, output):
    if output.exists():
        raise ValueError(f"Output directory already exists: {output}")
    dev, locked = read_json(dev_path), read_json(freeze_path)
    scores = dev_scores(data, dev)
    if (locked["phase"] != "frozen_dev" or locked["sha256"] != data.hashes
            or locked["dev_score_sha256"] != file_hash(dev_path)
            or locked["calibration"] != calibrate(scores, data.dev_labels())):
        raise ValueError("Frozen threshold does not match approved dev evidence")
    threshold = locked["calibration"]["chosen"]["threshold"]
    test = score_split(data, "test", model_root)
    results = {"snapshot_id": SNAPSHOT_ID, "threshold": threshold, "sha256": data.hashes,
               "runtime": {"dev": dev["runtime"], "test": test["runtime"]},
               "evidence_sha256": {p.name: file_hash(p) for p in (dev_path, freeze_path)},
               "splits": {"dev": measure(data, "dev", scores, threshold),
                          "test": measure(data, "test", test["scores"], threshold)}}
    summary = results["splits"]["test"]["summary"]
    results["quality_pass"] = delta(summary) >= 0
    output.mkdir(parents=True)
    write_json(output / "test_faiss_scores.json", test)
    write_json(output / "metrics.json", results)
    with (output / "report_search_eval.md").open("x", encoding="utf-8", newline="\n") as f:
        f.write(report_markdown(data, locked, results))
    print(json.dumps({"quality_pass": results["quality_pass"], "test": summary}))


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("check-inputs")
    score = sub.add_parser("score-dev")
    score.add_argument("--output", type=Path, required=True)
    freeze_cmd = sub.add_parser("freeze-dev")
    freeze_cmd.add_argument("--dev-scores", type=Path, required=True)
    freeze_cmd.add_argument("--approved-top1-rule", required=True, action="store_true")
    freeze_cmd.add_argument("--output", type=Path, required=True)
    test = sub.add_parser("evaluate-test")
    test.add_argument("--dev-scores", type=Path, required=True)
    test.add_argument("--frozen", type=Path, required=True)
    test.add_argument("--output-dir", type=Path, required=True)
    for command in (score, test):
        command.add_argument("--model-root", type=Path, default=REPO / "models")
    args = parser.parse_args()
    data = Evaluation()
    if args.mode == "check-inputs":
        print(json.dumps({"snapshot_id": SNAPSHOT_ID, "eligible_books": len(data.c30.books),
                          "pool_pairs": dict(Counter(data.queries[qid].split for qid, _ in data.labels)),
                          "queries": data.manifest["query_counts"]}))
    elif args.mode == "score-dev":
        write_json(args.output, score_split(data, "dev", args.model_root.resolve()))
        print(f"FAISS dev scores written: {args.output}")
    elif args.mode == "freeze-dev":
        freeze(data, args.dev_scores, args.output)
    else:
        evaluate(data, args.dev_scores, args.frozen, args.model_root.resolve(), args.output_dir)


if __name__ == "__main__":
    main()
