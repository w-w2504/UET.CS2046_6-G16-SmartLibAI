"""One controlled 9×5 RRF grid on locked DEV rankings and labels."""
from __future__ import annotations

import csv
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from datetime import datetime, timezone

from evaluation_toolkit import ndcg_at_10, precision_at_5, pool_data, unique_map, parse_label, digest


ROOT = Path(__file__).resolve().parent
DEV = ROOT / "local-output/dev-001"
INPUT = DEV / "dev_final_labels.json"
RANKS = DEV / "dev_rankings_private.tsv"
QUERIES = ROOT / "queries_final.tsv"
POOL = DEV / "dev_annotation_primary.tsv"
POOL_SHA = DEV / "dev_pool.sha256"


def main():
    pool_hash, pool, counts = pool_data(POOL, POOL_SHA)
    labels_doc = json.loads(INPUT.read_text(encoding="utf-8"))
    if (digest(INPUT) != "c250fe4e8f90ab15b80982d1c99b0fd5eb87aab2824458eb4e0101d40bd05e94"
            or labels_doc["pool_sha256"] != pool_hash):
        raise ValueError("DEV labels/pool differ from user lock")
    final = unique_map(labels_doc["labels"], "locked labels")
    if set(final) != set(pool):
        raise ValueError("Locked labels do not cover pool")
    grades = defaultdict(dict)
    for (q, b), row in final.items():
        grades[q][b] = parse_label(row)
    with QUERIES.open(encoding="utf-8-sig", newline="") as stream:
        forms = {r["query_id"]: r["form"] for r in csv.DictReader(stream, delimiter="\t") if r["split"] == "dev"}
    if set(forms) != set(counts):
        raise ValueError("DEV query set changed")
    raw = defaultdict(list)
    with RANKS.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            raw[(row["query_id"], row["method"])].append((int(row["rank"]), row["book_id"]))
    orders = {key: [bid for _, bid in sorted(rows)] for key, rows in raw.items()}
    if set(raw) != {(q, m) for q in counts for m in ("e5", "bm25", "rrf")}:
        raise ValueError("Saved rankings incomplete")
    for q in counts:
        if set(orders[q, "e5"]) | set(orders[q, "bm25"]) != set(grades[q]):
            raise ValueError(f"Saved E5/BM25 union differs from pool: {q}")

    baseline = {m: {q: {"ndcg_at_10": ndcg_at_10(orders[q, m], grades[q]),
                         "precision_at_5": precision_at_5(orders[q, m], grades[q])}
                    for q in counts} for m in ("e5", "bm25")}

    def fused(q, weight, constant):
        scores = defaultdict(Fraction)
        for method, amount in (("e5", weight), ("bm25", 1 - weight)):
            for rank, bid in enumerate(orders[q, method], 1):
                scores[bid] += amount / (constant + rank)
        return sorted(scores, key=lambda bid: (-scores[bid], bid))

    def win_tie_loss(method_rows, base_rows, metric):
        diffs = [method_rows[q][metric] - base_rows[q][metric] for q in counts]
        return {"win": sum(x > 1e-12 for x in diffs),
                "tie": sum(abs(x) <= 1e-12 for x in diffs),
                "loss": sum(x < -1e-12 for x in diffs)}

    trials = []
    for tenth in range(1, 10):
        weight = Fraction(tenth, 10)
        for constant in (10, 20, 40, 60, 100):
            per_query = {}
            for q in sorted(counts):
                order = fused(q, weight, constant)
                if set(order) != set(grades[q]):
                    raise ValueError(f"Fused pool mismatch: {q}")
                if weight == Fraction(2, 5) and constant == 60 and order != orders[q, "rrf"]:
                    raise ValueError("Grid implementation differs from locked P1 RRF")
                per_query[q] = {"form": forms[q], "ndcg_at_10": ndcg_at_10(order, grades[q]),
                                "precision_at_5": precision_at_5(order, grades[q])}
            macro = {metric: sum(row[metric] for row in per_query.values()) / len(per_query)
                     for metric in ("ndcg_at_10", "precision_at_5")}
            by_form = {form: {metric: sum(row[metric] for row in per_query.values() if row["form"] == form)
                                      / sum(row["form"] == form for row in per_query.values())
                              for metric in macro}
                       for form in ("descriptive", "short", "filtered")}
            trials.append({"e5_weight": float(weight), "bm25_weight": float(1 - weight),
                           "constant": constant, "candidate_depth": 20,
                           "macro": macro, "by_form": by_form, "per_query": per_query,
                           "win_tie_loss": {f"vs_{base}_{metric}": win_tie_loss(per_query, baseline[base], metric)
                                            for base in ("bm25", "e5") for metric in macro}})
    best = min(trials, key=lambda t: (-t["macro"]["ndcg_at_10"], -t["macro"]["precision_at_5"],
                                     abs(t["constant"] - 60), abs(t["e5_weight"] - .5),
                                     t["constant"], t["e5_weight"]))
    result = {"kind": "dev_rrf_grid", "selection_rule": ["max macro nDCG@10", "max macro P@5",
               "closest constant to 60", "weight closest to 0.5", "constant then E5 weight ascending"],
              "status": "PROVISIONAL: frozen DEV labels; primary source workbook not independently verified",
              "computed_at_utc": datetime.now(timezone.utc).isoformat(),
              "inputs_sha256": {"labels": digest(INPUT), "rankings": digest(RANKS),
                                "pool": pool_hash, "queries": digest(QUERIES)},
              "trials": trials, "best": {k: v for k, v in best.items() if k != "per_query"}}
    output = DEV / "dev_rrf_grid.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    csv_path = DEV / "dev_rrf_grid.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        fields = ["e5_weight", "bm25_weight", "constant", "candidate_depth", "ndcg_at_10", "precision_at_5",
                  "ndcg_descriptive", "ndcg_short", "ndcg_filtered", "p5_descriptive", "p5_short", "p5_filtered"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for t in trials:
            writer.writerow({"e5_weight": t["e5_weight"], "bm25_weight": t["bm25_weight"],
                             "constant": t["constant"], "candidate_depth": 20,
                             "ndcg_at_10": t["macro"]["ndcg_at_10"],
                             "precision_at_5": t["macro"]["precision_at_5"],
                             **{f"ndcg_{form}": t["by_form"][form]["ndcg_at_10"] for form in ("descriptive", "short", "filtered")},
                             **{f"p5_{form}": t["by_form"][form]["precision_at_5"] for form in ("descriptive", "short", "filtered")}})
    print(json.dumps({"trial_count": len(trials), "best": result["best"],
                      "output": str(output), "csv": str(csv_path)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
