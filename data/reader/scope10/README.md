# Scope10 Reader and RAG release candidate

The merged `checksums.json` retains the original `reader_v4` and `release` entries and records their source-file SHA-256; `validation.json` retains the original `rc1_validation` and `reader_acceptance` objects. No checksum or validation value was recomputed.

The user confirmed the Reader experience of all ten works on 04 December 2026. This is `USER_ACCEPTED` for reading, not a claim of absolute scholarly collation or a new rights grant. The approved work list and per-source rights notes, revisions, chapter IDs and text hashes are in `provenance.json`; the exact v3 and v4 edits are in the two transformation logs. Keep attribution and license metadata outside chapter text.

## Accepted works

Sống chết mặc bay; Cha con nghĩa nặng; Con nhà nghèo; Nửa chừng xuân; Sợi tóc; Anh phải sống; Sống mòn; Hai Thà cưới vợ; Thầy Chung trúng số; Dây oan.

The local RC is `data/snapshots/local-rag-scope10-rc1` (Git ignored). It has 306 catalog books, 306 book vectors, 10 distinct fulltext work IDs, 94 reading sections, 1,385 chunk vectors and 10 book-scoped chunk indexes. Its `books.faiss` SHA-256 is `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`. The RC manifest SHA-256 is `d65796c2aa5cf2d6c00ce2789621797127cd8039884ccfe8f69878a8d32e8e48`. See `validation.json` (key `rc1_validation`) for the local validation and API results. The separate release copy is `data/release/scope10/local-rag-scope10-rc1`, with manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba` and `thresholds.rag=-1.0`, identical to the evaluated stack manifest. Its catalog and index files retain the RC1 checksums. Keep this release copy in a separate snapshot root: catalog rows are bound to the immutable snapshot ID `local-rag-scope10-rc1`.

## Clean checkout rebuild from Git Reader v4

PR #44 now tracks the four Reader v4 files under `data/snapshots/local-reader-scope10-v4/`. A clean checkout can rebuild with this Git input and the pinned E5 cache, without any P3-local corpus, SQLite or FAISS. The required directory contains `manifest.json` (2,364 bytes, SHA-256 `973b600fd33086dcc6a4f629a7aacafdac0370462c3ef4da26a1cf0528d79332`), `catalog.sqlite` (16,830,464 bytes), `books.faiss` (470,061 bytes), and `mapping.jsonl` (66,630 bytes). The rebuild script verifies the pinned manifest and every file through the project snapshot validator before writing output. Its presence in Git records the current distribution state; this documentation does not extend or approve distribution rights.

PR #38 already tracks `data/demo/reader/reader-demo-v1/catalog.sqlite`, but only four of its 20 works intersect this accepted ten-work corpus. Their chapter IDs and text hashes match Reader v4. The other six accepted works are absent there, so PR #38 data alone cannot recreate Reader v4. Its `chapters.jsonl` is not tracked. Do not substitute that 20-work SQLite for Reader v4.

From a fresh checkout, with Python dependencies in `api/requirements.txt` and `pipeline/requirements-embedding.txt` and the pinned `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98` in the Hugging Face cache:

```powershell
$env:PYTHONPATH = 'api;pipeline;pipeline/scripts'
$readerV4 = 'data/snapshots/local-reader-scope10-v4'
$cache = Join-Path $env:USERPROFILE '.cache/huggingface/hub'
& .\.venv\Scripts\python.exe pipeline/scripts/rebuild_scope10_from_handoff.py `
  --reader-v4 $readerV4 `
  --output-root data/snapshots `
  --work-root data/reports/rag/scope10-rebuild `
  --tokenizer-cache $cache
```

The script builds accepted core and all ten RAG indexes with local E5, sets the evaluated `rag=-1.0` threshold, validates the finished snapshot, and compares all 14 payload file hashes with `checksums.json`. It never overwrites an existing output. The manifest SHA differs because the build timestamp, code commit and accepted-core manifest hash are new; matching payload hashes, counts, configuration and integrity establish content equivalence. The separately handed-off evaluated release retains its exact manifest SHA.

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

- A clean remote checkout at commit `088e495` was rebuilt directly from Git-tracked Reader v4 and pinned E5 on 2026-12-05. The build passed 306 books/book vectors, 10 Reader works, 94 sections, 1,385 chunk vectors, 10 indexes, SQLite integrity and 14/14 evaluated-release payload hashes. Search, Recommendation, Reader and RAG readiness passed. The generated manifest differs in timestamp, code commit and accepted-core manifest hash; original pinned-source reconstruction was not rerun.
- Source rights notes in `provenance.json` describe local Reader staging. User acceptance of reading quality does not approve broader fulltext distribution. Review distribution scope before placing any raw source text or snapshot in a PR/release.
- The frozen 30-question RAG evaluation is closed. On 18 test questions, citation structure is 3/3, user-confirmed AI-assisted claim support 6/6, and correct insufficient-evidence refusal 6/6. False refusal is 3/6; retrieval/context limitations and the small sample are documented in `data/evaluation/rag/report_rag_eval.md`. This does not imply perfect accuracy across the library.
- SPEC now requires at least 200 catalog books without a maximum of 300, and at least 10 distinct `work_id` for Reader/RAG. The existing 306 books remain intact.
- No OpenSpec specification or change directory is present in this worktree. The scoped normative edits are in `documents/SPEC.md`; create/sync an OpenSpec change only if the project adopts one for this decision.

## Preview

During RC1 validation, the isolated preview used http://127.0.0.1:3013/ with API at http://127.0.0.1:8013/api/v1/health and active RC `local-rag-scope10-rc1`. These ports are not a persistent handoff service. For the release copy, follow the operational handoff below and start a new local stack; open any accepted book, then select **Libby** in Reader. No main-stack snapshot was activated.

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

## Operational handoff (formerly HANDOFF.md)

## What is available

The evaluated release copy was recorded at `data/release/scope10/local-rag-scope10-rc1/` (Git ignored, 19,882,135 bytes); it is not supplied by a clean checkout and may be absent from a worktree. It reuses every catalog, prompt and FAISS artifact from RC1; only `manifest.json` differs. Its SHA-256 is `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`, exactly the manifest used by the frozen evaluation stack. `thresholds.rag=-1.0`; `thresholds.search=0.75`. The original RC1 under `data/snapshots/` was not modified for this release. `checksums.json` lists every file, size and checksum. The book index SHA-256 remains `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`.

The snapshot includes `catalog.sqlite`, `manifest.json`, `books.faiss`, ten `chunks/*.faiss` indexes and their `*.jsonl` mappings, and `rag_vi_v1.txt`. It has 306 catalog books and book vectors, 10 accepted fulltext works, 94 Reader sections and 1,385 RAG vectors. Keep the directory name `local-rag-scope10-rc1`: the SQLite records and mappings use that immutable ID. Use a separate snapshot root while both the original RC1 and release copy exist on one machine.

## Distribution categories

1. **Git:** the four pinned Reader v4 input files, code, SPEC, provenance/rights notes, quote-free transformation/evaluation summaries (`public-evidence.json`, `rag_eval_public_*`), protocol, metrics, `checksums.json` and these instructions. The original frozen evaluation dataset hash remains visible without publishing its quoted passages.
2. **Runtime handoff after rights clearance:** the 19.9 MB snapshot directory, transferred separately and verified against `checksums.json`. It is not in Git and needs no embedding or FAISS rebuild. Existing P4 practice committed `reader-demo-v1/catalog.sqlite` while keeping `chapters.jsonl` local and allowing `--restore-chapters-from`; that historical local demo decision does not grant public distribution rights for this scope10 copy.
3. **Pinned source download:** six Wikisource revisions/URLs and source hashes recorded per work in `provenance.json`. These are for authorized source acquisition and corpus reconstruction; a source URL alone is not a distribution grant.
4. **Model cache:** `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, downloaded to `models/hub/` or a separate `MODEL_ROOT`. It is not in the snapshot or Git.
5. **Do not distribute without further rights evidence:** raw source downloads, cached fulltext outside the committed Reader v4 input, the evaluated runtime release snapshot, the original evaluation dataset/live/review sheets with quotes, and detailed v3/v4 transformation and preflight logs. They remain in the recovery worktree; only their hashes and redacted summaries are in Git. `provenance.json` explicitly limits much of its existing approval to local Reader staging. Internal group use, exchange between members, and public GitHub distribution are distinct scopes. Do not include `.env`, keys, secrets, model cache, logs or intermediate snapshots.

No redistributable ZIP is produced while the distribution scope is unresolved. This does not affect local use of the validated snapshot. `provenance.json` records source URL/revision, author, licence notes, rights evidence and attribution; `public-evidence.json` records hashes and change counts. Detailed local logs `hyphen-transform-v3.json` and `reader-final-v4-transform.json` remain available in the recovery worktree. User reading acceptance is recorded in `validation.json` (key `reader_acceptance`); it does not extend rights.

## Receive, validate and activate

### Clean checkout route (Windows PowerShell)

Run from a new directory on a machine with Git, Python, Node/npm and access to the pinned Hugging Face model. Record the checked-out commit; P1 and P2 must use the **same** commit, rebuilt snapshot payload hashes and E5 revision. The 2026-12-05 clean checkout test at `088e495` passed 4/4 Reader v4 inputs, 14/14 release payloads and SQLite integrity; subsequent frontend-only commits do not change those inputs. This is reproducibility evidence, not a distribution-rights decision.

```powershell
git clone --branch feature/reader-rag-scope10 https://github.com/w-w2504/UET.CS2046_6-G16-SmartLibAI.git SmartLibAI
Set-Location SmartLibAI
git rev-parse HEAD
py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r api/requirements.txt -r pipeline/requirements-embedding.txt
npm --prefix web ci
& .\.venv\Scripts\hf.exe download intfloat/multilingual-e5-small `
  --revision fd1525a9fd15316a2d503bf26ab031a61d056e98 `
  --include '*.json' 'model.safetensors' 'sentencepiece.bpe.model' `
  --cache-dir models/hub
$env:PYTHONPATH = 'api;pipeline;pipeline/scripts'
& .\.venv\Scripts\python.exe pipeline/scripts/rebuild_scope10_from_handoff.py `
  --reader-v4 data/snapshots/local-reader-scope10-v4 `
  --output-root data/snapshots `
  --work-root data/reports/rag/scope10-rebuild `
  --tokenizer-cache models/hub
```

The build refuses to overwrite an existing `local-rag-scope10-rc1`; use a fresh checkout/output root. Its output must report `release_file_hash_mismatches: []`, 306 books, 10 works, 94 sections, 1,385 chunks and 10 indexes. The script checks the four Reader v4 input hashes and all 14 payload hashes. The 306 generated cover SVGs are already tracked under `web/public/covers/` and need no separate transfer. The evaluated release manifest hash above is **not** expected from a rebuild because build metadata changes; compare the 14 payloads and `rag=-1.0`.

In a second PowerShell terminal in the checkout root, start the API. Keep it running during activation:

```powershell
$env:PYTHONPATH = 'api;pipeline'
$env:MODEL_ROOT = Join-Path $PWD 'models'
$env:SMARTLIBAI_LOCAL_CORE = 'true'
$env:PUBLIC_ORIGIN = 'http://127.0.0.1:8000'
$env:SNAPSHOT_ROOT = Join-Path $PWD 'data/snapshots'
$env:CONTROL_ROOT = Join-Path $PWD 'data/control/native-local'
& .\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir api --host 127.0.0.1 --port 8000
```

In a third terminal, validate, activate and warm the query encoder without calling Gemini:

```powershell
$env:PYTHONPATH = 'api;pipeline'
$env:SMARTLIBAI_LOCAL_CORE = 'true'
$env:SNAPSHOT_ROOT = (Resolve-Path data/snapshots).Path
$env:CONTROL_ROOT = Join-Path $PWD 'data/control/native-local'
$env:MODEL_ROOT = Join-Path $PWD 'models'
& .\.venv\Scripts\python.exe -m ai_library.cli validate --snapshot local-rag-scope10-rc1
& .\.venv\Scripts\python.exe -m ai_library.cli activate --snapshot local-rag-scope10-rc1
$body = @{ q = 'tôi muốn tìm sách về cha mẹ'; k = 5; snapshot_id = 'local-rag-scope10-rc1' } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8000/api/v1/search -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health |
  Select-Object snapshot_id, catalog_ready, search_ready, recommend_ready, rag_ready
```

Health must report `local-rag-scope10-rc1` and all four readiness fields `True` before P1/P2 evaluation. In another terminal run `npm --prefix web run dev` and open `http://127.0.0.1:3000/?snapshot_id=local-rag-scope10-rc1`. Vite proxies `/api/v1` to port 8000 by default.

If using the prebuilt **evaluated** release after rights clearance, receive its complete directory out of band, put it at `data/snapshots/local-rag-scope10-rc1/` on a fresh checkout and check the manifest SHA-256 above plus all files in `checksums.json`. The recorded evaluation copy was at `data/release/scope10/local-rag-scope10-rc1/`; this path is not a required input to the clean rebuild. Do not mix it with the original RC1 manifest (`rag=null`). For Docker local, use [DEPLOY.md](../../../documents/DEPLOY.md#chạy-docker-trên-localhost) with `$snapshotId='local-rag-scope10-rc1'` and the verified directory. The runtime reads the manifest threshold; validation does not require Gemini.

## P1/P2 quality handoff

- **Shared artifact:** `data/snapshots/local-rag-scope10-rc1/` from the clean rebuild above, with the 14 payload hashes in `checksums.json`, `books.faiss` hash `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`, and `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`. If rights clearance permits transfer of the exact evaluated release, both members may use that instead; do not compare runs from different snapshot contents.
- **P1 Search:** evaluate BM25 and E5 Semantic Search on the 306-book snapshot using the same queries, filters and book_id labels. Compare with historical C39 evidence in `data/evaluation/search/`; Hybrid RRF is a possible follow-up only if the measured results justify it. The six successful frontend requests verify integration and ordering, **not** the Search quality gate.
- **P2 Recommendation:** evaluate TF–IDF and E5 Recommendation on the same snapshot, seed/exclude sets and work_id labels; compare with historical C40 evidence. Frontend integration and API readiness do not replace this evaluation.
- Keep the frozen RAG evaluation unchanged. Neither P1 nor P2 should interpret the rebuilt manifest's new timestamp/code commit as a payload change.

## Git-tracked build input

The four Reader v4 files now live in `data/snapshots/local-reader-scope10-v4/` in PR #44. Their byte sizes and hashes are in [checksums.json](checksums.json), totaling 17,369,519 bytes. Pass that directory to `pipeline/scripts/rebuild_scope10_from_handoff.py --reader-v4` as shown in [README.md](README.md#clean-checkout-rebuild-from-git-reader-v4). The script uses pinned local E5 and verifies output against the evaluated release payloads. Committing these bytes is a repository fact, not a new rights decision; retain source attribution and distribution review.

## Reproducibility boundary

A fresh remote checkout at PR HEAD `088e495bcef6251de0864fea2e71618eb60ad00f` rebuilt the snapshot from Git-tracked Reader v4 and the pinned E5 revision on 2026-12-05. SQLite integrity, 306 books/book vectors, 10 Reader works, 94 sections, 1,385 chunk vectors, 10 indexes and all 14 evaluated-release payload hashes passed. Local Catalog, Search, Recommendation, Reader and RAG readiness passed without a Gemini request. The new manifest differs from the frozen evaluation manifest only in build metadata; the release payloads and `rag=-1.0` match. Reconstruction directly from original pinned source pages was not rerun.

## Historical preparation records

The following records preserve the original PR preparation and acceptance statements. Some statements were superseded by the clean-checkout rebuild and later browser checks; use the operational handoff above for current commands. Paths inside these quoted records are historical and are not a current staging list.

The five `pipeline/scripts/fulltext_discovery/` files were exploratory source-discovery tools, not inputs to the current Reader v4 handoff or scope10 rebuild. They were archived outside the repository with per-file and ZIP SHA-256 checksums; the archive is not required for a clean rebuild. Source URLs, revisions, attribution and rights evidence remain in `provenance.json`, `NOTICE.md` and `public-evidence.json`.

### Former FINAL_ACCEPTANCE.md (historical)

````text
# Final scope10 release verification — 04-12-2026

**Status: READY_FOR_PR_WITH_DOCUMENTED_EXCEPTIONS.** The user accepted all ten Reader works, the catalog minimum of 200 with no maximum of 300, and the six AI-assisted RAG evidence comparisons. This file records verification, not an independent review or a formal acceptance certificate.

## RAG evaluation closure

The frozen dataset SHA-256 is `f8dfff2c88a02729fddd49997be80a49b5203a2a4ef9af907ec93d6c2808dba4`. The saved 12 dev and 18 test cases use the locked `-1.0` threshold. Metrics recomputed from saved live JSONL and the user-confirmed review sheet: citation structure 3/3 (100%), supported claims 6/6 (100%), correct insufficient-evidence refusal 6/6 (100%), false refusal 3/6 (50%), answer rate 3/18 (16.67%), out-of-scope accuracy 6/6 (100%), gold evidence in selected context 3/6 (50%), and status classification 15/18 (83.33%). There were zero service errors. The three quantitative SPEC gates pass on this test set. Answer correctness and semantic citation correctness were not separately judged. TEST-01 lacked gold in top-8; TEST-02 and TEST-04 had gold at ranks 5 and 7 but outside the four selected contexts. There is no evidence that the threshold blocked these three. False refusal, retrieval/context limits and small sample are accepted limitations; 6/6 support must not be generalized to all answers. Evaluation is closed.

## Release and module impact

| Module | Changed / preserved | Targeted evidence and outcome |
| --- | --- | --- |
| P1 Search | No Search code or ranking changes. All 306 book vectors and `books.faiss` are byte-identical to RC1; index SHA-256 is `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`. | Focused Search/catalog tests passed. After normal E5 warm-up, two representative Search queries with and without `has_fulltext=true` returned 200 and identical ordered results on RC1 and release. The initial cold request timed out at 504; no ranking regression was found. |
| P2 Recommendation | No algorithm or service changes. Same 306 book embeddings/index and metadata/summary. | Focused Recommendation contract/FAISS tests passed. Two seed books with and without `has_fulltext=true` returned 200 and identical ordered results on RC1 and release after warm-up. |
| P3 Data | SPEC/catalog criterion and documentation updated; 10 accepted fulltexts and lineage retained. | Release and RC1 have identical 14 manifest-listed files. SQLite integrity `ok`: 306 books, 10 fulltext books/work IDs, 94 chapters, 1,385 chunks and ten chunk indexes. Provenance, rights notes, attribution and transformation logs retained; excluded historical corpus is absent from the release copy. |
| P4 Reader/RAG/Bookshelf | Manifest capability and Reader heading fixes, citation handling, and a small stale-chapter fallback. No saved user data is deleted. | Release API check verified `has_fulltext=true` 10, `false` 296, ten TOCs/94 sections, 26 sampled chapters, and a metadata-only book without RAG. Prior RC1 also verified Search/Recommendation, RAG readiness and out-of-scope response. Current focused RAG/snapshot tests and frontend build passed. Bookshelf prefers the selected snapshot when resolving progress; stale chapter links go to that book's first available section. Browser automation is NOT_RUN due the existing environment mismatch; verify UI manually before merge. |

The local release copy at `data/release/scope10/local-rag-scope10-rc1/` uses the same manifest bytes as the evaluated stack (SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`), with `rag=-1.0`. The original RC1 (`rag=null`) remains intact. The release copy was validated under an independent snapshot root; all file hashes, counts and SQLite integrity pass. It is Git ignored and subject to the distribution limit in [HANDOFF.md](HANDOFF.md).

## Targeted verification and exceptions

- 53 focused RAG/snapshot tests and 153 focused Search/Recommendation/catalog tests passed; `npm --prefix web run build` passed. Release API checks above passed without a Gemini key; `rag_available=false` in that isolated runtime is expected because the provider is unconfigured, while the manifest capability is true. `git diff --check` passed.
- The first cold Search request returned 504 during encoder startup. Warm-up through the existing `QueryEncoderProvider` completed; all eight targeted Search/Recommendation baseline-versus-release cases then returned HTTP 200 with identical status and ordered book IDs, including `has_fulltext` filters. No Search/Recommendation code or algorithm was modified.
- Browser check is NOT_RUN: the available Windows computer-use tool stopped because URL policy enforcement is unsupported for the current browser. The local API and frontend served successfully, but no UI assertion was made. Manual checklist: open Catalog, Search and Recommendation; open an accepted work and verify source title/`Mục n/N`; navigate a saved citation to its highlighted passage; switch snapshots; in a fixture/local browser profile, use a saved chapter removed from scope10 and confirm fallback without erasing history or bookmarks. No real user data should be edited.
- Existing rights evidence authorizes local Reader staging, not broad redistribution. The public PR replaces source-bearing evaluation and transformation logs with quote-free IDs, hashes, counts and metrics; original artifacts remain local with SHA-256 recorded in `public-evidence.json`. No runtime ZIP or raw fulltext is placed in Git; a rights-cleared out-of-band handoff remains required. Clean-checkout and original-source rebuilds were not executed.
- At preparation, remote `develop` was `e0543468f4b1aaaaf7ce4aab8d18e8d31be9d53f`; local `develop` was older at `a43eea034d528d0d625dabfd862be2c89f6e7333`. Experiment HEAD was `b8c09eccc3f50ba8fc630b363556ee170e43af6c`, with merge-base `e0543468f4b1aaaaf7ce4aab8d18e8d31be9d53f`. The clean PR branch starts at remote develop and contains only the rights-safe allowlist. The main worktree is untouched; this PR must not merge the experiment history.
````

### Former PR.md (historical)

````text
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
````

### Former pr-include.txt (historical stage list)

````text
.gitignore
README.md
api/scripts/evaluate_rag.py
api/src/services/rag_qa.py
api/tests/test_rag_qa.py
data/README.md
data/evaluation/rag/.gitignore
data/evaluation/rag/README.md
data/evaluation/rag/rag_eval_approval.json
data/evaluation/rag/rag_eval_cases.sha256
data/evaluation/rag/rag_eval_dev_results.jsonl
data/evaluation/rag/rag_eval_metrics.json
data/evaluation/rag/rag_eval_protocol.md
data/evaluation/rag/rag_eval_public_cases.jsonl
data/evaluation/rag/rag_eval_public_live.jsonl
data/evaluation/rag/rag_eval_public_review.csv
data/evaluation/rag/rag_eval_test_results.jsonl
data/evaluation/rag/rag_threshold_lock.json
data/evaluation/rag/rag_threshold_sweep.csv
data/evaluation/rag/report_rag_eval.md
data/reader/scope10/FINAL_ACCEPTANCE.md
data/reader/scope10/HANDOFF.md
data/reader/scope10/NOTICE.md
data/reader/scope10/PR.md
data/reader/scope10/README.md
data/reader/scope10/pr-include.txt
data/reader/scope10/provenance.json
data/reader/scope10/public-evidence.json
data/reader/scope10/rc1-validation.json
data/reader/scope10/reader-acceptance.json
data/reader/scope10/release-checksums.json
documents/DEPLOY.md
documents/SPEC.md
pipeline/ai_library/rag_snapshot.py
pipeline/scripts/build_scope10_rag.py
pipeline/scripts/finalize_scope10_corpus.py
pipeline/scripts/fulltext_discovery/README.md
pipeline/scripts/fulltext_discovery/__init__.py
pipeline/scripts/fulltext_discovery/cli.py
pipeline/scripts/fulltext_discovery/deep_preflight.py
pipeline/scripts/fulltext_discovery/prepare_song_mon.py
pipeline/scripts/reader_final_v4.py
pipeline/scripts/reader_hyphen_audit.py
pipeline/scripts/verify_scope10_rag.py
pipeline/tests/test_rag_snapshot_capability.py
web/src/components/ExploreBookCard.tsx
web/src/components/ReaderAnnotations.tsx
web/src/components/ReaderAssistantPanel.tsx
web/src/pages/BookshelfPage.tsx
web/src/pages/ReaderPage.tsx
web/src/styles/reader.css
web/vite.config.ts
data/reader/scope10/reader-v4-checksums.json
pipeline/scripts/rebuild_scope10_from_handoff.py
````
