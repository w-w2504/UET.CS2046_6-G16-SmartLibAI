# Proposed PR: Finalize accepted Reader scope10 and evaluated RAG release

**Base:** `develop`. **Head:** `feature/reader-rag-scope10`, created at remote `develop` commit `e0543468f4b1aaaaf7ce4aab8d18e8d31be9d53f`. Recheck remote at push time.

## PR description

The user confirmed all ten scope10 Reader works, the team's catalog minimum of 200 without a maximum of 300 (retaining all 306 books and embeddings), and the minimum of 10 distinct fulltext/RAG `work_id`. The six RAG claim comparisons were confirmed as **AI-assisted** evidence review, not independent review. The frozen 30-question evaluation meets the three quantitative gates on its test set at `rag_threshold=-1.0`; false refusal is 3/6. This PR fixes RAG manifest capability, Reader headings/citation handling and stale-chapter navigation, and adds delivery/reproducibility guidance. The release manifest is byte-identical to the evaluated one. No embedding, FAISS or corpus rebuild is included.

**Tested:** 53 focused RAG/snapshot tests, 153 focused Search/Recommendation/catalog tests, frontend production build, release snapshot CLI validation in an independent root, SQLite integrity, all 14 manifest file checksums, manifest equality with the evaluated stack, and Reader API for ten TOCs/26 chapters. After E5 warm-up, eight Search/Recommendation cases (two queries, two seeds, each with and without `has_fulltext`) returned HTTP 200 and identical ordered results on RC1 and release. Frozen test evaluation: citations 3/3, supported claims 6/6, correct refusals 6/6, false refusals 3/6, answer rate 3/18, out-of-scope 6/6, gold context 3/6, status classification 15/18. Browser automation is NOT_RUN because the available Windows browser lacks URL policy enforcement in the computer-use tool. See `FINAL_ACCEPTANCE.md`.

## Include (exact paths proposed)

The exact staging allowlist is `pr-include.txt` beside this file. It includes SPEC/README/deployment, provenance, quote-free source/transform notice and evidence summary, release checksums and handoff, manifest/Reader fixes, focused tests, the evaluation runner, protocol, retrieval IDs/scores, sweep, threshold lock, metrics, public case/live/review extracts and final reports. The original dataset, live/review sheets and detailed transformation logs remain local with hashes recorded in `public-evidence.json`. Stage only this list; never use `git add .`.

The rights-safe candidate set was checked for missing files, secret patterns, hardcoded user paths and trailing whitespace. The complete staged diff remains the final pre-commit check.

- `pr-include.txt` is the authoritative path-by-path list. All listed files were selected from the experiment worktree; no historical branch is proposed as the PR head.

## Exclude

All `data/snapshots/*`, `data/release/*`, `data/reports/*`, `data/control/reader-*`, `.env`, keys, model cache, original source downloads, runtime logs and staging outputs. Source-bearing evaluation originals and v3/v4 transformation/preflight logs are Git ignored in this worktree; their local originals are retained in the recovery worktree. Leave the unused `reader_incremental_snapshot.py`, `reader_recovery_pilot.py` and `smoke_scope10_live.py` outside the PR. `reader_hyphen_audit.py` is included because `reader_final_v4.py` imports it.

The rights notes currently cover local Reader staging only, so the public PR contains quote-free derivatives and no runtime snapshot. A rights-cleared out-of-band snapshot transfer remains a dependency before shared release activation. The quantitative RAG gate passes on the current small test set; do not claim whole-system perfection or fully verified clean-checkout/source rebuild.

## Integration order

1. The clean `feature/reader-rag-scope10` worktree starts at remote `develop` commit `e0543468f4b1aaaaf7ce4aab8d18e8d31be9d53f`. Only allowlisted files belong in the PR. Do not cherry-pick or merge the experiment branch or `feature/data-embedding`: both carry earlier P3 commits outside this PR. Main worktree, backups and stashes stay untouched.
2. Stage the explicit allowlist, inspect `git diff --cached`, commit `feat(reader-rag): deliver accepted scope10 snapshot integration`, push this branch without force, and open a PR into `develop`. Do not merge the PR here.
3. Ask anh Tuấn to review Reader/RAG/FAISS; ask P1 and P2 owners to check their functional touchpoints. Public GitHub review does not include the full snapshot or source-bearing evaluation originals.

## Review notes and limitations

The reviewer should check the SPEC minima, rights/provenance, manifest hash and threshold, citation mapping, stale Reader chapter fallback, and whether the exact stage list excludes runtime data. Snapshot handoff instructions are in `HANDOFF.md`; cross-module evidence and exceptions are in `FINAL_ACCEPTANCE.md`. The accepted limitations are false refusal 50%, retrieval/context selection limits and the small frozen test set. Remaining operational exceptions: snapshot distribution rights are unresolved, browser UI automation NOT_RUN (tool URL policy limitation), and clean-checkout/original-source rebuild NOT_RUN. These are documented, not hidden by the RAG gate PASS.
