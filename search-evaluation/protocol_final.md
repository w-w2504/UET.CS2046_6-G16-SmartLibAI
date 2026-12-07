# Scope10 Semantic Search evaluation protocol

Status: DEV and TEST evaluation completed on the locked Scope10 snapshot. The TEST labels cover the pool; a separate adjudicator identity and time are unavailable for three disagreements.

## Frozen inputs and methods

- Snapshot `local-rag-scope10-rc1`, manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`: 306 Search eligible books, 306 book embeddings, 384 dimensions. Search similarity uses title, authors, genres, topics and summary, not full text.
- E5: `intfloat/multilingual-e5-small`, revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, `query:`/`passage:` prefixes, normalized vectors and FAISS `IndexFlatIP`.
- BM25 on the same representation, `k1=1.5`, `b=0.75`. Both methods filter before ranking and break ties by ascending `book_id`.
- RRF P1: E5/BM25 0.4/0.6, k=60, depth 20. DEV grid tried E5 weight 0.1–0.9 in steps of 0.1 and k in {10,20,40,60,100}. Select by macro nDCG@10, then P@5, then closeness to k=60 and balanced weights. The winner, RRF 0.5/0.5 k=60 depth 20, was locked before TEST in `local-output/test-001/test_lock.json`. No tuning after TEST.
- TEST v2 SHA-256 `0af1990dbc7148477fe17e22eb6ba8a2510ab66fd9224298b5a709791592b5b8`: 30 questions (15 descriptive, 9 short, 6 filtered). DEV has 20 unchanged questions. No question is excluded from macro scoring.

## Pool and relevance

- Each query uses the union of E5 and BM25 top-20. RRF only reorders the union. TEST has 889 pooled query–book pairs. Private rankings and scores are separate from blind annotation workbooks.
- Label 0: does not answer the need. Label 1: genuinely partly answers it. Label 2: directly and clearly answers it. Judges use intent, filters and book metadata/summary, not method, score or rank. Do not infer unrecorded book content.
- Independent crosscheck is `ceil(0.2 × pool size)` per query with candidates. TEST has 187 such pairs; TEST-030 has no candidates. Preserve original first and second judgments. Differences require a recorded final decision and reason.
- The supplied final TEST workbook contains 889 labels. Three TEST-024 disagreements have primary 0, crosscheck 1 and final 0 with decision notes. The workbook and Work script do not contain a distinct adjudicator ID or time. Do not infer or fabricate these fields.

## Metrics and quality gate

- `DCG@10 = Σ (2^rel_i−1)/log2(i+1)`; `nDCG@10 = DCG@10/IDCG@10` using ideal order from the judged pool. If no relevant book is in the pool, nDCG=0.
- `P@5 = count(label≥1 among top five)/5`; missing positions contribute zero. Macro is the arithmetic mean over all 30 TEST queries, including TEST-030 with zero candidates.
- Report per-query results, form aggregates, macro, win/tie/loss and absolute/relative deltas versus BM25. Compare algorithms only on the same query set; DEV-to-TEST score differences do not measure algorithm improvement.
- SPEC Search quality gate: selected method's mean TEST nDCG@10 is no lower than the strongest Search baseline on that TEST set. Metric performance, source provenance and N01 latency are separate checks.
- Do not label books outside the pool as irrelevant or claim full-corpus recall. Do not change TEST labels or weights after scoring.

## Artifacts and reproducibility

- DEV and TEST final labels, query/config locks, pooled annotations, private rankings, metric JSON/CSV and checksums are in `local-output/dev-001` and `local-output/test-001`; these local directories are ignored by Git. Select reviewed artifacts explicitly for the PR.
- `python search-evaluation/verify_test_artifacts.py` checks the blind pool and sample; `python search-evaluation/verify_frozen_metrics.py` recomputes saved metrics read-only. Import/score scripts refuse to overwrite final artifacts.
- Production Search remains E5 + FAISS. RRF was evaluated but not integrated. Raw RRF score must never be compared with the E5 cosine threshold for `weak_match`.
