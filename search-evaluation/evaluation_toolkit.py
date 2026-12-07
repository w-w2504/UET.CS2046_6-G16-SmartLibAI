"""Strict DEV label import, independent review, adjudication, and pooled scoring.

The scoring command accepts only a fully adjudicated human label artifact. AI
proposals cannot pass the import gate because human identity and time are required.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
import json
from math import ceil, log2
from pathlib import Path


METADATA = ("query_text", "filters_json", "title", "authors", "genres", "topics", "summary")
METHODS = ("e5", "bm25", "rrf")


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def expected_checksum(pool: Path, checksum_file: Path) -> str:
    line = checksum_file.read_text(encoding="utf-8").strip().splitlines()
    if len(line) != 1 or line[0].split() != [digest(pool), pool.name]:
        raise ValueError("Pool checksum mismatch")
    return digest(pool)


def read_rows(path: Path) -> list[dict]:
    if path.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            if "Annotation" not in workbook.sheetnames:
                raise ValueError("Missing Annotation sheet")
            rows = workbook["Annotation"].values
            header = next(rows)
            if len(header) != len(set(header)):
                raise ValueError("Duplicate workbook headers")
            return [dict(zip(header, ("" if v is None else v for v in row))) for row in rows]
        finally:
            workbook.close()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def write_json(path: Path, value: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_tsv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pair(row: dict) -> tuple[str, str]:
    query_id, book_id = str(row.get("query_id", "")).strip(), str(row.get("book_id", "")).strip()
    if not query_id.startswith("S10-DEV-") or not book_id:
        raise ValueError(f"Invalid DEV pair: {query_id}, {book_id}")
    return query_id, book_id


def unique_map(rows: list[dict], name: str) -> dict[tuple[str, str], dict]:
    result = {}
    for row in rows:
        key = pair(row)
        if key in result:
            raise ValueError(f"Duplicate pair in {name}: {key}")
        result[key] = row
    return result


def pool_data(pool: Path, checksum_file: Path) -> tuple[str, dict[tuple[str, str], dict], dict[str, int]]:
    pool_hash = expected_checksum(pool, checksum_file)
    entries = unique_map(read_rows(pool), "pool")
    counts = Counter(query_id for query_id, _ in entries)
    if not entries or len(counts) != 20 or any(n == 0 for n in counts.values()):
        raise ValueError("Expected 20 nonempty DEV queries")
    return pool_hash, entries, counts


def parse_label(row: dict, field: str = "relevance_label") -> int:
    raw = row.get(field, "")
    if isinstance(raw, bool):
        raise ValueError("Boolean is not a relevance label")
    text = str(raw).strip()
    if text not in {"0", "1", "2"}:
        raise ValueError(f"Missing or invalid {field}: {text!r}")
    return int(text)


def require_timestamp(raw: object, field: str) -> str:
    value = str(raw or "").strip()
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"Invalid {field}: {value!r}") from error
    if not value or ("T" not in value and " " not in value) or parsed.year < 2000:
        raise ValueError(f"Invalid {field}: {value!r}")
    return value


def import_labels(input_path: Path, pool: Path, checksum_file: Path, output: Path,
                  role: str, sample: Path | None = None, primary: Path | None = None) -> dict:
    if role not in {"primary", "crosscheck"}:
        raise ValueError("Role must be primary or crosscheck")
    pool_hash, pool_rows, counts = pool_data(pool, checksum_file)
    submitted = unique_map(read_rows(input_path), "submitted labels")
    if not submitted or set(submitted) - set(pool_rows):
        raise ValueError("Submitted IDs outside pool or no labels")
    if role == "primary" and set(submitted) != set(pool_rows):
        raise ValueError("Primary coverage incomplete")
    if role == "crosscheck":
        if sample is None:
            raise ValueError("Crosscheck requires the frozen sample")
        selected = unique_map(read_rows(sample), "crosscheck sample")
        if set(submitted) != set(selected) or set(selected) - set(pool_rows):
            raise ValueError("Crosscheck IDs differ from frozen sample")
        per_query = Counter(query_id for query_id, _ in submitted)
        if any(per_query[q] < ceil(n * .2) for q, n in counts.items()):
            raise ValueError("Crosscheck below 20% for a DEV query")
    primary_labels = None
    if primary is not None:
        primary_labels = load_imported(primary, pool_hash, "primary", set(pool_rows))
    output_rows = []
    for key, row in sorted(submitted.items()):
        source = pool_rows[key]
        for field in METADATA:
            if field in row and str(row[field] or "") != str(source.get(field, "") or ""):
                raise ValueError(f"Metadata mismatch for {key}: {field}")
        direct = row.get("relevance_label", "")
        alternate = row.get("relevance", "")
        if direct not in ("", None) and alternate not in ("", None) and str(direct).strip() != str(alternate).strip():
            raise ValueError(f"Conflicting official labels for {key}")
        label = parse_label({"relevance_label": alternate if direct in ("", None) else direct})
        annotator = str(row.get("annotator_id", "") or "").strip()
        annotated_at = row.get("annotated_at", "")
        if not annotator or not annotated_at:
            raise ValueError(f"Human annotator identity/time required for {key}")
        annotated_at = require_timestamp(annotated_at, "annotated_at")
        if primary_labels and key in primary_labels and annotator == primary_labels[key]["annotator_id"]:
            raise ValueError(f"Crosscheck must have an independent annotator for {key}")
        output_rows.append({"query_id": key[0], "book_id": key[1], "relevance_label": label,
                            "annotator_id": annotator, "annotated_at": annotated_at,
                            "evidence_note": str(row.get("evidence_note", "") or "")})
    result = {"kind": "human_labels", "role": role, "pool_sha256": pool_hash,
              "source_sha256": digest(input_path), "labels": output_rows}
    if digest(pool) != pool_hash:
        raise ValueError("Pool changed during import")
    write_json(output, result)
    return result


def load_imported(path: Path, pool_hash: str, role: str,
                  pool_keys: set[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("kind") != "human_labels" or data.get("role") != role or data.get("pool_sha256") != pool_hash:
        raise ValueError(f"Invalid {role} imported labels or pool checksum")
    rows = unique_map(data.get("labels", []), role)
    if not rows or set(rows) - pool_keys or (role == "primary" and set(rows) != pool_keys):
        raise ValueError(f"Invalid {role} pair coverage")
    for row in rows.values():
        parse_label(row)
        if not row.get("annotator_id") or not row.get("annotated_at"):
            raise ValueError(f"Missing {role} human provenance")
        require_timestamp(row["annotated_at"], "annotated_at")
    return rows


def validate_crosscheck(cross: dict[tuple[str, str], dict], counts: dict[str, int]) -> None:
    per_query = Counter(query_id for query_id, _ in cross)
    if any(per_query[q] < ceil(n * .2) for q, n in counts.items()):
        raise ValueError("Crosscheck below 20% for a DEV query")


def disagreement_rows(primary: dict, cross: dict) -> list[dict]:
    result = []
    for key in sorted(cross):
        if key not in primary:
            raise ValueError("Crosscheck pair outside primary")
        if cross[key]["annotator_id"] == primary[key]["annotator_id"]:
            raise ValueError("Crosscheck annotator not independent")
        first, second = parse_label(primary[key]), parse_label(cross[key])
        if first != second:
            result.append({"query_id": key[0], "book_id": key[1],
                           "primary_label": first, "second_label": second,
                           "primary_annotator_id": primary[key]["annotator_id"],
                           "second_annotator_id": cross[key]["annotator_id"]})
    return result


def export_disagreements(primary_path: Path, cross_path: Path, pool: Path,
                         checksum_file: Path, output: Path) -> list[dict]:
    pool_hash, pool_rows, counts = pool_data(pool, checksum_file)
    primary = load_imported(primary_path, pool_hash, "primary", set(pool_rows))
    cross = load_imported(cross_path, pool_hash, "crosscheck", set(pool_rows))
    validate_crosscheck(cross, counts)
    rows = disagreement_rows(primary, cross)
    write_tsv(output, ["query_id", "book_id", "primary_label", "second_label",
                       "primary_annotator_id", "second_annotator_id"], rows)
    return rows


def adjudicate(primary_path: Path, cross_path: Path, decisions_path: Path, pool: Path,
               checksum_file: Path, output: Path) -> dict:
    pool_hash, pool_rows, counts = pool_data(pool, checksum_file)
    primary = load_imported(primary_path, pool_hash, "primary", set(pool_rows))
    cross = load_imported(cross_path, pool_hash, "crosscheck", set(pool_rows))
    validate_crosscheck(cross, counts)
    disagreements = disagreement_rows(primary, cross)
    needed = {(r["query_id"], r["book_id"]) for r in disagreements}
    decisions = unique_map(read_rows(decisions_path), "adjudication")
    if set(decisions) != needed:
        raise ValueError("Adjudication must resolve exactly all disagreements")
    for key, row in decisions.items():
        parse_label(row, "final_label")
        if not all(str(row.get(f, "") or "").strip() for f in ("adjudicator_id", "adjudicated_at", "reason")):
            raise ValueError(f"Missing adjudicator identity, time, or reason for {key}")
        require_timestamp(row["adjudicated_at"], "adjudicated_at")
    final = []
    for key, first in sorted(primary.items()):
        label = parse_label(decisions[key], "final_label") if key in needed else parse_label(first)
        final.append({"query_id": key[0], "book_id": key[1], "relevance_label": label})
    result = {"kind": "adjudicated_human_labels", "pool_sha256": pool_hash,
              "primary_sha256": digest(primary_path), "crosscheck_sha256": digest(cross_path),
              "decisions_sha256": digest(decisions_path), "crosscheck_pairs": len(cross),
              "disagreement_count": len(disagreements), "labels": final}
    if digest(pool) != pool_hash:
        raise ValueError("Pool changed during adjudication")
    write_json(output, result)
    return result


def ndcg_at_10(order: list[str], grades: dict[str, int]) -> float:
    dcg = sum((2 ** grades[book] - 1) / log2(rank + 1) for rank, book in enumerate(order[:10], 1))
    ideal = sorted(grades.values(), reverse=True)[:10]
    ideal_dcg = sum((2 ** grade - 1) / log2(rank + 1) for rank, grade in enumerate(ideal, 1))
    return dcg / ideal_dcg if ideal_dcg else 0.0


def precision_at_5(order: list[str], grades: dict[str, int]) -> float:
    return sum(grades[book] >= 1 for book in order[:5]) / 5


def score_dev(final_path: Path, ranks_path: Path, pool: Path, checksum_file: Path,
              output: Path) -> dict:
    pool_hash, pool_rows, counts = pool_data(pool, checksum_file)
    final = json.loads(final_path.read_text(encoding="utf-8"))
    if final.get("kind") != "adjudicated_human_labels" or final.get("pool_sha256") != pool_hash:
        raise ValueError("Only adjudicated human labels for this exact pool may be scored")
    labels = unique_map(final.get("labels", []), "final labels")
    if set(labels) != set(pool_rows):
        raise ValueError("Final label coverage/IDs differ from pool")
    grades = defaultdict(dict)
    for (query_id, book_id), row in labels.items():
        grades[query_id][book_id] = parse_label(row)
    ranks = defaultdict(list)
    with ranks_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            method, key = row.get("method"), pair(row)
            if method not in METHODS or key not in labels:
                raise ValueError("Unknown method or ranked ID outside reviewed pool")
            try:
                rank = int(row["rank"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError("Invalid rank") from error
            ranks[(method, key[0])].append((rank, key[1]))
    expected_groups = {(method, q) for method in METHODS for q in counts}
    if set(ranks) != expected_groups:
        raise ValueError("Missing method/query rankings")
    for query_id in counts:
        e5 = {book for _, book in ranks[("e5", query_id)]}
        bm25 = {book for _, book in ranks[("bm25", query_id)]}
        fused = {book for _, book in ranks[("rrf", query_id)]}
        pooled = {book for q, book in pool_rows if q == query_id}
        if e5 | bm25 != pooled or fused != pooled:
            raise ValueError(f"Ranking union differs from frozen pool for {query_id}")
    report = []
    for method, query_id in sorted(expected_groups):
        rows = sorted(ranks[(method, query_id)])
        if (len(rows) > (counts[query_id] if method == "rrf" else 20)
                or [rank for rank, _ in rows] != list(range(1, len(rows) + 1))
                or len({book for _, book in rows}) != len(rows)):
            raise ValueError("Rankings must have unique IDs and contiguous ranks")
        order = [book for _, book in rows]
        report.append({"method": method, "query_id": query_id,
                       "ndcg_at_10": ndcg_at_10(order, grades[query_id]),
                       "precision_at_5": precision_at_5(order, grades[query_id]),
                       "relevant_in_pool": sum(value >= 1 for value in grades[query_id].values()),
                       "ranked_count": len(order)})
    macro = {method: {metric: sum(r[metric] for r in report if r["method"] == method) / len(counts)
                      for metric in ("ndcg_at_10", "precision_at_5")}
             for method in METHODS}
    result = {"kind": "dev_pooled_metrics", "pool_sha256": pool_hash,
              "final_labels_sha256": digest(final_path), "rankings_sha256": digest(ranks_path),
              "query_count": len(counts), "zero_relevant_queries": sum(not any(grades[q].values()) for q in counts),
              "per_query": report, "macro": macro}
    if digest(pool) != pool_hash:
        raise ValueError("Pool changed during scoring")
    write_json(output, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import-labels")
    importer.add_argument("--input", type=Path, required=True)
    importer.add_argument("--role", choices=("primary", "crosscheck"), required=True)
    importer.add_argument("--sample", type=Path)
    importer.add_argument("--primary", type=Path)
    disagree = commands.add_parser("disagreements")
    disagree.add_argument("--primary", type=Path, required=True)
    disagree.add_argument("--crosscheck", type=Path, required=True)
    adj = commands.add_parser("adjudicate")
    adj.add_argument("--primary", type=Path, required=True)
    adj.add_argument("--crosscheck", type=Path, required=True)
    adj.add_argument("--decisions", type=Path, required=True)
    scorer = commands.add_parser("score-dev")
    scorer.add_argument("--final", type=Path, required=True)
    scorer.add_argument("--rankings", type=Path, required=True)
    for command in (importer, disagree, adj, scorer):
        command.add_argument("--pool", type=Path, required=True)
        command.add_argument("--pool-sha", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "import-labels":
        result = import_labels(args.input, args.pool, args.pool_sha, args.out, args.role, args.sample, args.primary)
        print(f"Imported {len(result['labels'])} {args.role} human labels")
    elif args.command == "disagreements":
        print(f"Exported {len(export_disagreements(args.primary, args.crosscheck, args.pool, args.pool_sha, args.out))} disagreements")
    elif args.command == "adjudicate":
        result = adjudicate(args.primary, args.crosscheck, args.decisions, args.pool, args.pool_sha, args.out)
        print(f"Adjudicated {len(result['labels'])} pool pairs; {result['disagreement_count']} disagreements")
    else:
        result = score_dev(args.final, args.rankings, args.pool, args.pool_sha, args.out)
        print(f"Scored {result['query_count']} DEV queries from adjudicated human labels")


if __name__ == "__main__":
    main()
