"""Known-answer synthetic fixture; never reads DEV labels or private rankings."""
from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluation_toolkit as toolkit


class ToolkitFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pool = self.root / "pool.tsv"
        self.pool_sha = self.root / "pool.sha256"
        self.primary_tsv = self.root / "primary.tsv"
        self.cross_tsv = self.root / "cross.tsv"
        self.sample = self.root / "sample.tsv"
        self.primary_json = self.root / "primary.json"
        self.cross_json = self.root / "cross.json"
        self.decisions = self.root / "decisions.tsv"
        self.final = self.root / "final.json"
        self.ranks = self.root / "ranks.tsv"
        self.metrics = self.root / "metrics.json"
        fields = ["query_id", "query_text", "filters_json", "book_id", "title", "authors", "genres", "topics", "summary", "relevance_label", "annotator_id", "annotated_at", "evidence_note"]
        pool, primary, cross, ranks = [], [], [], []
        for n in range(1, 21):
            q = f"S10-DEV-{n:03d}"
            for b in range(1, 6):
                base = {"query_id": q, "query_text": f"Fixture {n}", "filters_json": "{}", "book_id": f"B{b}",
                        "title": f"Book {b}", "authors": "Fixture author", "genres": "Fixture", "topics": "", "summary": "Synthetic metadata",
                        "relevance_label": "", "annotator_id": "", "annotated_at": "", "evidence_note": ""}
                pool.append(base)
                primary.append({**base, "relevance_label": str(2 if n == 1 and b == 1 else 1 if n == 1 and b == 2 else 0),
                                "annotator_id": "human-a", "annotated_at": "2026-12-06T09:00:00+07:00"})
                if b == 1:
                    cross.append({**base, "relevance_label": "0", "annotator_id": "human-b",
                                  "annotated_at": "2026-12-06T10:00:00+07:00"})
            for method in toolkit.METHODS:
                order = [1, 2, 3, 4, 5] if method == "e5" else [5, 4, 3, 2, 1] if method == "bm25" else [2, 1, 3, 4, 5]
                for rank, b in enumerate(order, 1):
                    ranks.append({"query_id": q, "method": method, "rank": rank, "book_id": f"B{b}", "score": ""})
        toolkit.write_tsv(self.pool, fields, pool)
        self.pool_sha.write_text(f"{toolkit.digest(self.pool)}  {self.pool.name}\n", encoding="utf-8")
        toolkit.write_tsv(self.primary_tsv, fields, primary)
        toolkit.write_tsv(self.cross_tsv, fields, cross)
        toolkit.write_tsv(self.sample, fields, [{**r, "relevance_label": "", "annotator_id": "", "annotated_at": ""} for r in cross])
        toolkit.write_tsv(self.decisions, ["query_id", "book_id", "final_label", "adjudicator_id", "adjudicated_at", "reason"],
                          [{"query_id": "S10-DEV-001", "book_id": "B1", "final_label": 2,
                            "adjudicator_id": "human-c", "adjudicated_at": "2026-12-06T11:00:00+07:00", "reason": "Synthetic fixture resolution"}])
        toolkit.write_tsv(self.ranks, ["query_id", "method", "rank", "book_id", "score"], ranks)

    def import_both(self):
        toolkit.import_labels(self.primary_tsv, self.pool, self.pool_sha, self.primary_json, "primary")
        toolkit.import_labels(self.cross_tsv, self.pool, self.pool_sha, self.cross_json, "crosscheck", self.sample, self.primary_json)

    def test_known_answer_full_pipeline(self):
        self.import_both()
        disagreements = toolkit.export_disagreements(self.primary_json, self.cross_json, self.pool, self.pool_sha, self.root / "disagreements.tsv")
        self.assertEqual([(r["query_id"], r["book_id"]) for r in disagreements], [("S10-DEV-001", "B1")])
        final = toolkit.adjudicate(self.primary_json, self.cross_json, self.decisions, self.pool, self.pool_sha, self.final)
        self.assertEqual(len(final["labels"]), 100)
        result = toolkit.score_dev(self.final, self.ranks, self.pool, self.pool_sha, self.metrics)
        by_method = {(r["method"], r["query_id"]): r for r in result["per_query"]}
        q = "S10-DEV-001"
        self.assertAlmostEqual(by_method[("e5", q)]["ndcg_at_10"], 1.0)
        self.assertAlmostEqual(by_method[("e5", q)]["precision_at_5"], .4)
        ideal = 3 + 1 / math.log2(3)
        expected_rrf = (1 + 3 / math.log2(3)) / ideal
        self.assertAlmostEqual(by_method[("rrf", q)]["ndcg_at_10"], expected_rrf)
        self.assertAlmostEqual(result["macro"]["e5"]["ndcg_at_10"], .05)
        self.assertAlmostEqual(result["macro"]["e5"]["precision_at_5"], .02)
        self.assertEqual(result["zero_relevant_queries"], 19)

    def test_import_rejects_coverage_checksum_and_same_annotator(self):
        self.import_both()
        with self.assertRaisesRegex(ValueError, "coverage"):
            toolkit.import_labels(self.cross_tsv, self.pool, self.pool_sha, self.root / "bad.json", "primary")
        bad_sha = self.root / "bad.sha256"
        bad_sha.write_text("0" * 64 + "  pool.tsv\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "checksum"):
            toolkit.import_labels(self.primary_tsv, self.pool, bad_sha, self.root / "bad.json", "primary")
        rows = toolkit.read_rows(self.cross_tsv)
        rows[0]["annotator_id"] = "human-a"
        same_person = self.root / "same-person.tsv"
        toolkit.write_tsv(same_person, list(rows[0]), rows)
        with self.assertRaisesRegex(ValueError, "independent"):
            toolkit.import_labels(same_person, self.pool, self.pool_sha, self.root / "bad.json", "crosscheck", self.sample, self.primary_json)

    def test_xlsx_official_label_import(self):
        from openpyxl import Workbook
        rows = toolkit.read_rows(self.primary_tsv)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Annotation"
        fields = list(rows[0]) + ["relevance"]
        sheet.append(fields)
        for row in rows:
            sheet.append([row[field] for field in rows[0]] + [None])
        xlsx = self.root / "human-primary.xlsx"
        workbook.save(xlsx)
        result = toolkit.import_labels(xlsx, self.pool, self.pool_sha, self.primary_json, "primary")
        self.assertEqual(len(result["labels"]), 100)
        self.assertEqual(result["labels"][0]["relevance_label"], 2)

    def test_ratio_adjudication_and_score_gate(self):
        self.import_both()
        rows = toolkit.read_rows(self.cross_tsv)
        too_few = self.root / "too-few.tsv"
        toolkit.write_tsv(too_few, list(rows[0]), rows[1:])
        too_few_sample = self.root / "too-few-sample.tsv"
        toolkit.write_tsv(too_few_sample, list(rows[0]), rows[1:])
        with self.assertRaisesRegex(ValueError, "20%"):
            toolkit.import_labels(too_few, self.pool, self.pool_sha, self.root / "bad.json", "crosscheck", too_few_sample)
        empty_decisions = self.root / "empty.tsv"
        toolkit.write_tsv(empty_decisions, ["query_id", "book_id", "final_label", "adjudicator_id", "adjudicated_at", "reason"], [])
        with self.assertRaisesRegex(ValueError, "exactly all disagreements"):
            toolkit.adjudicate(self.primary_json, self.cross_json, empty_decisions, self.pool, self.pool_sha, self.final)
        with self.assertRaisesRegex(ValueError, "Only adjudicated"):
            toolkit.score_dev(self.primary_json, self.ranks, self.pool, self.pool_sha, self.metrics)


if __name__ == "__main__":
    unittest.main()
