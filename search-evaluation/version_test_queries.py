"""Create a frozen TEST-only query revision while retaining the DEV source file."""
from __future__ import annotations

import csv
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
from unicodedata import normalize


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "queries_final.tsv"
DEST = ROOT / "queries_test_v2.tsv"
DIFF = ROOT / "queries_test_v2_diff.tsv"
HISTORY = ROOT.parent / "local-output/historical-p1/SmartLibAI_P1_C30_C39_handoff/c39-rrf-r8-20261128/draft_test_queries.csv"
C30 = ROOT.parent / "data/evaluation/search/search_eval_cases.csv"

CHANGES = {
    "S10-TEST-007": ("Tôi muốn học cách mô phỏng quá trình điều chế tín hiệu bằng MATLAB và Simulink để hiểu nguyên lý truyền dữ liệu.", "transmission_practice"),
    "S10-TEST-015": ("Có sách nào hướng dẫn nhận ra sai lầm khi phán đoán vội và kiểm tra suy luận bằng quan sát thực tế?", "reasoning"),
    "S10-TEST-017": ("Chúa tàu Kim Quy", "exact_title"),
    "S10-TEST-026": ("Tôi muốn đọc toàn văn một tiểu thuyết kể về người cha phải xa con rồi tìm cách nối lại tình thân.", "family_fulltext_filter"),
}


def norm(value: str) -> str:
    return " ".join(normalize("NFC", value).casefold().split())


def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        fields, rows = reader.fieldnames, list(reader)
    if fields != ["query_id", "split", "form", "query_text", "filters_json", "intent"] or len(rows) != 50:
        raise ValueError("Unexpected source dataset structure")
    old = {r["query_id"]: r.copy() for r in rows}
    for row in rows:
        if row["query_id"] in CHANGES:
            if row["split"] != "test":
                raise ValueError("Attempt to modify DEV")
            row["query_text"], row["intent"] = CHANGES[row["query_id"]]
    assert {r["query_id"] for r in rows if r["split"] == "dev"} == {k for k, v in old.items() if v["split"] == "dev"}
    assert all(row == old[row["query_id"]] for row in rows if row["split"] == "dev")
    assert sum(row != old[row["query_id"]] for row in rows) == 4
    assert sum(r["form"] == "descriptive" for r in rows if r["split"] == "test") == 15
    assert sum(r["form"] == "short" for r in rows if r["split"] == "test") == 9
    assert sum(r["form"] == "filtered" for r in rows if r["split"] == "test") == 6
    assert all(r["filters_json"] == old[r["query_id"]]["filters_json"] for r in rows)
    assert len({norm(r["query_text"]) for r in rows}) == 50
    for row in rows:
        json.loads(row["filters_json"])

    with HISTORY.open(encoding="utf-8-sig", newline="") as f:
        historical = [r["query_text"] for r in csv.DictReader(f)]
    with C30.open(encoding="utf-8-sig", newline="") as f:
        c30 = [r["query_text"] for r in csv.DictReader(f)]
    others = [r["query_text"] for r in rows if r["query_id"] not in CHANGES] + historical + c30
    for qid, (text, _) in CHANGES.items():
        if norm(text) in {norm(s) for s in others}:
            raise ValueError(f"Exact duplicate query: {qid}")
    with DEST.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    with DIFF.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["query_id", "form", "filters_json", "old_query", "new_query"], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            qid = row["query_id"]
            if qid in CHANGES:
                writer.writerow({"query_id": qid, "form": row["form"], "filters_json": row["filters_json"],
                                 "old_query": old[qid]["query_text"], "new_query": row["query_text"]})
    checks = {"source_sha256": sha256(SOURCE.read_bytes()).hexdigest(),
              "v2_sha256": sha256(DEST.read_bytes()).hexdigest(),
              "diff_sha256": sha256(DIFF.read_bytes()).hexdigest(),
              "utf8_strict": True, "dev_unchanged": True, "test_forms": {"descriptive": 15, "short": 9, "filtered": 6},
              "changed_ids": list(CHANGES)}
    (ROOT / "queries_test_v2_manifest.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    for qid, (text, _) in CHANGES.items():
        closest = max(others, key=lambda s: SequenceMatcher(None, norm(text), norm(s)).ratio())
        print(qid, "closest string overlap", round(SequenceMatcher(None, norm(text), norm(closest)).ratio(), 3), closest)


if __name__ == "__main__":
    main()
