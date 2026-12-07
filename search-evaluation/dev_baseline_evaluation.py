"""Audit supplied DEV labels, score saved rankings, and report pooled baseline.

Reads existing artifacts only. Never alters labels, rankings, pool, or snapshot.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
import json
from math import ceil
from pathlib import Path
import tempfile

import evaluation_toolkit as toolkit


def audit(final_path: Path, evidence_root: Path, pool: Path, pool_sha: Path,
          sample: Path) -> dict:
    pool_hash, pool_rows, counts = toolkit.pool_data(pool, pool_sha)
    final = json.loads(final_path.read_text(encoding="utf-8"))
    if final.get("kind") != "adjudicated_human_labels" or final.get("pool_sha256") != pool_hash:
        raise ValueError("Final artifact kind or pool checksum mismatch")
    final_rows = toolkit.unique_map(final.get("labels", []), "final labels")
    if set(final_rows) != set(pool_rows) or len(final_rows) != 609:
        raise ValueError("Final label coverage/IDs differ from pool")
    label_counts = Counter(toolkit.parse_label(row) for row in final_rows.values())

    primary_path = evidence_root / "work/dev_primary_imported.json"
    cross_path = evidence_root / "work/dev_cross_imported.json"
    decisions_path = evidence_root / "outputs/dev_adjudication_confirmed.tsv"
    for field, path in (("primary_sha256", primary_path), ("crosscheck_sha256", cross_path),
                        ("decisions_sha256", decisions_path)):
        if toolkit.digest(path) != final.get(field):
            raise ValueError(f"Referenced {field} does not match evidence file")
    primary = toolkit.load_imported(primary_path, pool_hash, "primary", set(pool_rows))
    cross = toolkit.load_imported(cross_path, pool_hash, "crosscheck", set(pool_rows))
    toolkit.validate_crosscheck(cross, counts)
    selected = toolkit.unique_map(toolkit.read_rows(sample), "frozen sample")
    if set(selected) != set(cross) or len(cross) != 128:
        raise ValueError("Crosscheck differs from frozen 128-pair sample")
    disagreements = toolkit.disagreement_rows(primary, cross)
    if len(disagreements) != final.get("disagreement_count") or len(cross) != final.get("crosscheck_pairs"):
        raise ValueError("Disagreement/crosscheck counts differ from final artifact")
    decisions = toolkit.unique_map(toolkit.read_rows(decisions_path), "decisions")
    needed = {(row["query_id"], row["book_id"]) for row in disagreements}
    if set(decisions) != needed:
        raise ValueError("Decisions do not resolve exactly the 8 disagreements")
    disagreement_map = {(row["query_id"], row["book_id"]): row for row in disagreements}
    for key, row in decisions.items():
        disagreement = disagreement_map[key]
        if (int(row["primary_label"]) != disagreement["primary_label"]
                or int(row["second_label"]) != disagreement["second_label"]):
            raise ValueError(f"Decision source labels mismatch: {key}")
        toolkit.parse_label(row, "final_label")
        if not str(row.get("reason", "")).strip() or not str(row.get("adjudicator_id", "")).strip():
            raise ValueError(f"Adjudication reason/identity missing: {key}")
        toolkit.require_timestamp(row["adjudicated_at"], "adjudicated_at")
    for key in pool_rows:
        expected = (toolkit.parse_label(decisions[key], "final_label") if key in decisions
                    else toolkit.parse_label(primary[key]))
        if toolkit.parse_label(final_rows[key]) != expected:
            raise ValueError(f"Final label differs from primary/adjudication: {key}")

    # Confirm the independent workbook bytes are the source recorded by import.
    primary_source_hash = json.loads(primary_path.read_text(encoding="utf-8"))["source_sha256"]
    cross_source_hash = json.loads(cross_path.read_text(encoding="utf-8"))["source_sha256"]
    available_sources = [p for p in (evidence_root / "outputs").glob("*.xlsx") if not p.name.startswith("~$")]
    available_sources += [p for p in pool.parent.glob("*.xlsx") if not p.name.startswith("~$")]
    source_matches = {"primary": [], "crosscheck": []}
    for path in available_sources:
        file_hash = toolkit.digest(path)
        if file_hash == primary_source_hash:
            source_matches["primary"].append(str(path))
        if file_hash == cross_source_hash:
            source_matches["crosscheck"].append(str(path))
    if not source_matches["crosscheck"]:
        raise ValueError("Imported crosscheck source workbook unavailable")
    with tempfile.TemporaryDirectory() as temporary:
        temp = Path(temporary)
        cross_reimport = toolkit.import_labels(Path(source_matches["crosscheck"][0]), pool,
                                                pool_sha, temp / "cross.json", "crosscheck",
                                                sample, primary_path)
        if cross_reimport != json.loads(cross_path.read_text(encoding="utf-8")):
            raise ValueError("Crosscheck source workbook does not reproduce imported artifact")
        if source_matches["primary"]:
            primary_reimport = toolkit.import_labels(Path(source_matches["primary"][0]), pool,
                                                      pool_sha, temp / "primary.json", "primary")
            if primary_reimport != json.loads(primary_path.read_text(encoding="utf-8")):
                raise ValueError("Primary source workbook does not reproduce imported artifact")

    # Crosscheck the human confirmation workbook against the eight decision rows.
    from openpyxl import load_workbook
    confirmed_path = evidence_root / "outputs/dev_annotation_adjudication_confirmed.xlsx"
    workbook = load_workbook(confirmed_path, read_only=True, data_only=True)
    try:
        sheet_rows = list(workbook["Bất đồng"].values)
    finally:
        workbook.close()
    confirmed = {(row[0], row[1]): row for row in sheet_rows[1:] if row[0] and row[1]}
    if set(confirmed) != needed:
        raise ValueError("Confirmed workbook does not contain exactly the disagreements")
    for key, row in decisions.items():
        sheet_row = confirmed[key]
        if (int(sheet_row[3]) != int(row["primary_label"])
                or int(sheet_row[4]) != int(row["second_label"])
                or int(sheet_row[14]) != int(row["final_label"])
                or sheet_row[15] != row["reason"]
                or sheet_row[16] != row["adjudicator_id"]):
            raise ValueError(f"Confirmed workbook differs from decision TSV: {key}")

    issues = []
    if not source_matches["primary"]:
        issues.append("Không tìm thấy workbook chấm chính có SHA-256 khớp source_sha256 của dev_primary_imported.json; chỉ kiểm chứng được artifact import, danh tính và thời điểm trong artifact đó.")
    status = "PROVISIONAL" if issues else "COMPLETED"
    return {"status": status, "issues": issues, "final_sha256": toolkit.digest(final_path),
            "pool_sha256": pool_hash, "labels": dict(sorted(label_counts.items())),
            "pairs": len(final_rows), "queries": len(counts), "crosscheck_pairs": len(cross),
            "crosscheck_per_query": dict(sorted(Counter(q for q, _ in cross).items())),
            "crosscheck_minimum_passed": all(sum(q == query_id for q, _ in cross) >= ceil(n * .2)
                                              for query_id, n in counts.items()),
            "primary_annotators": dict(Counter(row["annotator_id"] for row in primary.values())),
            "crosscheck_annotators": dict(Counter(row["annotator_id"] for row in cross.values())),
            "adjudicators": dict(Counter(row["adjudicator_id"] for row in decisions.values())),
            "disagreements": len(disagreements), "resolved_disagreements": len(decisions),
            "source_sha256": {"primary": primary_source_hash, "crosscheck": cross_source_hash},
            "source_matches": source_matches,
            "confirmed_adjudication_workbook_sha256": toolkit.digest(confirmed_path)}


def comparisons(metrics: dict, queries_path: Path, pool: Path, final_path: Path,
                rankings_path: Path) -> dict:
    with queries_path.open(encoding="utf-8-sig", newline="") as stream:
        forms = {row["query_id"]: row["form"] for row in csv.DictReader(stream, delimiter="\t")
                if row["split"] == "dev"}
    final = json.loads(final_path.read_text(encoding="utf-8"))
    grades = defaultdict(dict)
    for row in final["labels"]:
        grades[row["query_id"]][row["book_id"]] = int(row["relevance_label"])
    rank_lists = defaultdict(list)
    with rankings_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            rank_lists[(row["query_id"], row["method"])].append((int(row["rank"]), row["book_id"]))
    rank_lists = {key: [book for _, book in sorted(rows)] for key, rows in rank_lists.items()}
    pool_rows = toolkit.unique_map(toolkit.read_rows(pool), "pool")
    titles = {key: row["title"] for key, row in pool_rows.items()}
    by_query = defaultdict(dict)
    for row in metrics["per_query"]:
        by_query[row["query_id"]][row["method"]] = row
    rows = []
    for query_id in sorted(by_query):
        item = {"query_id": query_id, "form": forms[query_id],
                "relevant_in_pool": sum(v >= 1 for v in grades[query_id].values()),
                "metrics": by_query[query_id]}
        missing = {}
        for method in toolkit.METHODS:
            order = rank_lists[(query_id, method)]
            top10 = set(order[:10])
            retrieved = set(order)
            missing[method] = [{"book_id": book, "title": titles[(query_id, book)],
                                "label": grade,
                                "cause_within_pool": "retrieval" if book not in retrieved else "ranking"}
                               for book, grade in grades[query_id].items()
                               if grade >= 1 and book not in top10]
        item["relevant_outside_top10"] = missing
        rows.append(item)
    win_tie_loss = {}
    for first, second in (("e5", "bm25"), ("rrf", "bm25"), ("rrf", "e5")):
        for metric in ("ndcg_at_10", "precision_at_5"):
            diff = [by_query[q][first][metric] - by_query[q][second][metric] for q in by_query]
            win_tie_loss[f"{first}_vs_{second}_{metric}"] = {
                "win": sum(v > 1e-12 for v in diff),
                "tie": sum(abs(v) <= 1e-12 for v in diff),
                "loss": sum(v < -1e-12 for v in diff)}
    by_form = {}
    for form in ("descriptive", "short", "filtered"):
        selected = [item for item in rows if item["form"] == form]
        by_form[form] = {method: {metric: sum(item["metrics"][method][metric] for item in selected) / len(selected)
                                   for metric in ("ndcg_at_10", "precision_at_5")}
                         for method in toolkit.METHODS}
    return {"per_query": rows, "win_tie_loss": win_tie_loss,
            "delta_vs_bm25": {method: {metric: metrics["macro"][method][metric] - metrics["macro"]["bm25"][metric]
                                       for metric in ("ndcg_at_10", "precision_at_5")}
                              for method in ("e5", "rrf")},
            "by_form": by_form}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--dev-dir", type=Path, required=True)
    parser.add_argument("--queries", type=Path, required=True)
    args = parser.parse_args()
    dev = args.dev_dir
    final = dev / "dev_final_labels.json"
    pool = dev / "dev_annotation_primary.tsv"
    pool_sha = dev / "dev_pool.sha256"
    rankings = dev / "dev_rankings_private.tsv"
    manifest = json.loads((dev / "run_manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("dev_queries") != 20 or manifest.get("test_queries_ranked") != 0
            or manifest.get("pool_pairs") != 609
            or manifest.get("rrf") != {"e5_weight": "2/5", "bm25_weight": "3/5",
                                       "constant": 60, "candidate_depth": 20,
                                       "tie_break": "book_id ascending"}):
        raise ValueError("Saved run manifest does not match locked DEV baseline")
    evidence = audit(final, args.evidence_root, pool, pool_sha, dev / "dev_annotation_independent.tsv")
    report_name = "dev_baseline_provisional.json" if evidence["status"] == "PROVISIONAL" else "dev_baseline_completed.json"
    metrics_path = dev / report_name
    metrics = toolkit.score_dev(final, rankings, pool, pool_sha, metrics_path)
    analysis = comparisons(metrics, args.queries, pool, final, rankings)
    report = {"status": evidence["status"], "evidence": evidence,
              "rrf_config": {"e5_weight": 0.4, "bm25_weight": 0.6, "constant": 60,
                             "candidate_depth": 20},
              "metrics": metrics, "analysis": analysis}
    toolkit.write_json(metrics_path, report)
    print(json.dumps({"status": report["status"], "report": str(metrics_path),
                      "pairs": evidence["pairs"], "labels": evidence["labels"],
                      "macro": metrics["macro"], "zero_relevant_queries": metrics["zero_relevant_queries"],
                      "issues": evidence["issues"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
