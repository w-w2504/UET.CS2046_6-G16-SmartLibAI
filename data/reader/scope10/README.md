# Scope10 Reader and RAG release candidate

The user confirmed the Reader experience of all ten works on 04 December 2026. This is `USER_ACCEPTED` for reading, not a claim of absolute scholarly collation or a new rights grant. The approved work list and per-source rights notes, revisions, chapter IDs and text hashes are in `provenance.json`; the exact v3 and v4 edits are in the two transformation logs. Keep attribution and license metadata outside chapter text.

## Accepted works

Sống chết mặc bay; Cha con nghĩa nặng; Con nhà nghèo; Nửa chừng xuân; Sợi tóc; Anh phải sống; Sống mòn; Hai Thà cưới vợ; Thầy Chung trúng số; Dây oan.

The local RC is `data/snapshots/local-rag-scope10-rc1` (Git ignored). It has 306 catalog books, 306 book vectors, 10 distinct fulltext work IDs, 94 reading sections, 1,385 chunk vectors and 10 book-scoped chunk indexes. Its `books.faiss` SHA-256 is `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`. The RC manifest SHA-256 is `d65796c2aa5cf2d6c00ce2789621797127cd8039884ccfe8f69878a8d32e8e48`. See `rc1-validation.json` for the local validation and API results. The separate release copy is `data/release/scope10/local-rag-scope10-rc1`, with manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba` and `thresholds.rag=-1.0`, identical to the evaluated stack manifest. Its catalog and index files retain the RC1 checksums. Keep this release copy in a separate snapshot root: catalog rows are bound to the immutable snapshot ID `local-rag-scope10-rc1`.

## Portable rebuild from a verified Reader v4 handoff

A clean PR #44 checkout can use an authorized, out-of-band Reader v4 directory without any machine-specific P3 path. The required directory contains `manifest.json` (2,364 bytes, SHA-256 `973b600fd33086dcc6a4f629a7aacafdac0370462c3ef4da26a1cf0528d79332`), `catalog.sqlite` (16,830,464 bytes), `books.faiss` (470,061 bytes), and `mapping.jsonl` (66,630 bytes). The rebuild script verifies the pinned manifest and every file through the project snapshot validator before writing output. Obtain this directory only through an authorized transfer; this documentation does not grant redistribution rights.

PR #38 already tracks `data/demo/reader/reader-demo-v1/catalog.sqlite`, but only four of its 20 works intersect this accepted ten-work corpus. Their chapter IDs and text hashes match Reader v4. The other six accepted works are absent there, so PR #38 data alone cannot recreate Reader v4. Its `chapters.jsonl` is not tracked. Do not substitute that 20-work SQLite for Reader v4.

From a fresh checkout, with Python dependencies in `api/requirements.txt` and `pipeline/requirements-embedding.txt` and the pinned `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98` in the Hugging Face cache:

```powershell
$env:PYTHONPATH = 'api;pipeline;pipeline/scripts'
$readerV4 = '<authorized handoff directory>/local-reader-scope10-v4'
$cache = Join-Path $env:USERPROFILE '.cache/huggingface/hub'
& .\.venv\Scripts\python.exe pipeline/scripts/rebuild_scope10_from_handoff.py `
  --reader-v4 $readerV4 `
  --output-root data/snapshots `
  --work-root data/reports/rag/scope10-rebuild `
  --tokenizer-cache $cache
```

The script builds accepted core and all ten RAG indexes with local E5, sets the evaluated `rag=-1.0` threshold, validates the finished snapshot, and compares all 14 payload file hashes with `release-checksums.json`. It never overwrites an existing output. The manifest SHA differs because the build timestamp, code commit and accepted-core manifest hash are new; matching payload hashes, counts, configuration and integrity establish content equivalence. The separately handed-off evaluated release retains its exact manifest SHA.

For local serving, set `SMARTLIBAI_LOCAL_CORE=true` and a localhost `PUBLIC_ORIGIN`. Start the API before `ai_library.cli activate`; activation waits for its acknowledgement.

## Historical rebuild lineage

Run from the repository root, with `PYTHONPATH=api;pipeline;pipeline/scripts` on Windows and the requirements in `api/requirements.txt` and `pipeline/requirements-embedding.txt`. Use new output IDs; no script overwrites an existing snapshot. The historical commands below reconstruct the original lineage. For a portable rebuild from the verified Reader v4 handoff, use the command above; older core and source cache are not needed for that route. Do not commit a runtime snapshot or raw fulltext without a separate distribution decision.

```powershell
$env:PYTHONPATH = 'api;pipeline;pipeline/scripts'
$python = '.\.venv\Scripts\python.exe'
& $python pipeline/scripts/finalize_scope10_corpus.py --source data/snapshots/local-reader-scope10-v4 --output data/snapshots/local-reader-scope10-accepted-v1 --report data/reports/rag/scope10-v1/reader-acceptance.json
& $python pipeline/scripts/build_scope10_rag.py --source data/snapshots/local-reader-scope10-accepted-v1 --old-rag data/snapshots/local-rag-qa-p3-v1 --report-root data/reports/rag/scope10-v1 --output data/snapshots/local-rag-scope10-v1 --tokenizer-cache "$env:USERPROFILE\.cache\huggingface\hub"
& $python -m ai_library.rag_snapshot --source data/snapshots/local-reader-scope10-accepted-v1 --chunks data/reports/rag/scope10-v1/chunks.jsonl --bundle data/reports/rag/scope10-v1/indexes --output-dir data/snapshots/local-rag-scope10-rc1 --tokenizer-cache "$env:USERPROFILE\.cache\huggingface\hub"
```

The first two commands document the original lineage and are **not required to re-encode this RC** when the accepted core and verified chunk bundle are already available. The last command copied the verified 1,385-vector bundle into the new RC and updated the capability manifest; it did not load E5 weights or rebuild FAISS. `--old-rag` is optional for a fresh build but omitting it requires local E5 embedding for every chunk. The tokenization step requires the pinned E5 tokenizer revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`.

```powershell
$env:SNAPSHOT_ROOT = (Resolve-Path data/snapshots).Path
$env:CONTROL_ROOT = (Resolve-Path data/control/reader-scope10).Path
$env:SMARTLIBAI_LOCAL_CORE = 'true'
& $python -m ai_library.cli validate --snapshot local-rag-scope10-rc1
& $python -m ai_library.cli activate --snapshot local-rag-scope10-rc1
& $python pipeline/scripts/verify_scope10_rag.py --snapshot data/snapshots/local-rag-scope10-rc1 --report data/reports/rag/scope10-v1/rc1-retrieval-validation.json
```

The RC was built and validated locally. Its chunk index files, book index, catalog metadata/summary, chapter text and paragraph text are byte or row identical to the already tested RAG v1 (excluding the new snapshot ID and manifest). The Reader UI uses a neutral `Mục n/N` progress label and chapter titles from source, so a preface does not shift chapter numbering.

## Distribution and evaluation closure

- A clean checkout does **not** contain the original Reader v4 snapshot, pinned source cache, or the accepted core/chunk bundle. They are intentionally Git ignored. The six pinned source revisions and hashes are recorded here, but the full old Reader lineage also depends on historical snapshots and locally preserved source material. A clean checkout plus the authorized Reader v4 handoff and pinned E5 cache was rebuilt on 2026-12-05: all 14 payload hashes matched the evaluated release, and local Search, Recommendation, Reader and RAG readiness passed. Git-only rebuild still lacks the Reader v4 handoff. A rights-reviewed source acquisition or artifact handoff with hash verification is required before claiming independent reproducibility.
- Source rights notes in `provenance.json` describe local Reader staging. User acceptance of reading quality does not approve broader fulltext distribution. Review distribution scope before placing any raw source text or snapshot in a PR/release.
- The frozen 30-question RAG evaluation is closed. On 18 test questions, citation structure is 3/3, user-confirmed AI-assisted claim support 6/6, and correct insufficient-evidence refusal 6/6. False refusal is 3/6; retrieval/context limitations and the small sample are documented in `data/evaluation/rag/report_rag_eval.md`. This does not imply perfect accuracy across the library.
- SPEC now requires at least 200 catalog books without a maximum of 300, and at least 10 distinct `work_id` for Reader/RAG. The existing 306 books remain intact.
- No OpenSpec specification or change directory is present in this worktree. The scoped normative edits are in `documents/SPEC.md`; create/sync an OpenSpec change only if the project adopts one for this decision.

## Preview

During RC1 validation, the isolated preview used http://127.0.0.1:3013/ with API at http://127.0.0.1:8013/api/v1/health and active RC `local-rag-scope10-rc1`. These ports are not a persistent handoff service. For the release copy, follow `HANDOFF.md` and start a new local stack; open any accepted book, then select **Libby** in Reader. No main-stack snapshot was activated.

Browser automation screenshots for the RC: **NOT_RUN**. The existing Node/browser automation version mismatch remains; API checks and frontend build passed, and the direct links below are available for manual review.

| Work | Open Reader |
| --- | --- |
| Sống chết mặc bay | [Read](http://127.0.0.1:3013/read/B_acdaa0b8-2348-4cbb-b68c-0f75aa2bc51b/H_9fb6f307-f624-463f-885e-7bfcc1f04b9d?snapshot_id=local-rag-scope10-rc1) |
| Cha con nghĩa nặng | [Read](http://127.0.0.1:3013/read/SLB_B0001/H_0252acfd-151c-4af6-a646-2553e6d077fd?snapshot_id=local-rag-scope10-rc1) |
| Con nhà nghèo | [Read](http://127.0.0.1:3013/read/B_cdd4a3dc-ce1b-4840-b9ee-3344862da924/H_9ac749cd-739f-4c8b-87cc-ae0b199407b6?snapshot_id=local-rag-scope10-rc1) |
| Nửa chừng xuân | [Read](http://127.0.0.1:3013/read/B_a00f6ca8-6bad-4214-b8fd-20871232352b/H_dee4bcce-bb6e-4eb7-aa63-88cdf99eff82?snapshot_id=local-rag-scope10-rc1) |
| Sợi tóc | [Read](http://127.0.0.1:3013/read/B_a05863b4-54fc-48a5-883f-826f06cb96e2/H_052516fa-988a-5838-a2fe-a84f9dbe78d9?snapshot_id=local-rag-scope10-rc1) |
| Anh phải sống | [Read](http://127.0.0.1:3013/read/B_07ec13f8-396a-4f20-a33e-d1dfcd3cd7a8/H_ae3eb11a-1132-5aff-875c-4055f5c5d127?snapshot_id=local-rag-scope10-rc1) |
| Sống mòn | [Read](http://127.0.0.1:3013/read/SLB_B0005/H_8045bd95-cf84-51e6-91b3-cc5d4558d470?snapshot_id=local-rag-scope10-rc1) |
| Hai Thà cưới vợ | [Read](http://127.0.0.1:3013/read/B_88ecc589-bf4f-4521-8fa6-f1157931c797/H_e81ac18a-b5cc-5aab-973f-4177be73b30f?snapshot_id=local-rag-scope10-rc1) |
| Thầy Chung trúng số | [Read](http://127.0.0.1:3013/read/B_ece10aa1-7984-446c-90c8-b2f1d81704e3/H_16ec3cdc-9a52-51b8-97e2-7a8217715498?snapshot_id=local-rag-scope10-rc1) |
| Dây oan | [Read](http://127.0.0.1:3013/read/B_67af733c-b8eb-462c-8e32-d22924b8f640/H_3f079827-65d2-58cf-a6d2-081de7333751?snapshot_id=local-rag-scope10-rc1) |
