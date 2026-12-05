# Scope10 snapshot handoff

## What is available

The local release copy is `data/release/scope10/local-rag-scope10-rc1/` (Git ignored, 19,882,135 bytes). It reuses every catalog, prompt and FAISS artifact from RC1; only `manifest.json` differs. Its SHA-256 is `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`, exactly the manifest used by the frozen evaluation stack. `thresholds.rag=-1.0`; `thresholds.search=0.75`. The original RC1 under `data/snapshots/` is unchanged. `release-checksums.json` lists every file, size and checksum. The book index SHA-256 remains `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`.

The snapshot includes `catalog.sqlite`, `manifest.json`, `books.faiss`, ten `chunks/*.faiss` indexes and their `*.jsonl` mappings, and `rag_vi_v1.txt`. It has 306 catalog books and book vectors, 10 accepted fulltext works, 94 Reader sections and 1,385 RAG vectors. Keep the directory name `local-rag-scope10-rc1`: the SQLite records and mappings use that immutable ID. Use a separate snapshot root while both the original RC1 and release copy exist on one machine.

## Distribution categories

1. **Git:** the four pinned Reader v4 input files, code, SPEC, provenance/rights notes, quote-free transformation/evaluation summaries (`public-evidence.json`, `rag_eval_public_*`), protocol, metrics, `release-checksums.json` and these instructions. The original frozen evaluation dataset hash remains visible without publishing its quoted passages.
2. **Runtime handoff after rights clearance:** the 19.9 MB snapshot directory, transferred separately and verified against `release-checksums.json`. It is not in Git and needs no embedding or FAISS rebuild. Existing P4 practice committed `reader-demo-v1/catalog.sqlite` while keeping `chapters.jsonl` local and allowing `--restore-chapters-from`; that historical local demo decision does not grant public distribution rights for this scope10 copy.
3. **Pinned source download:** six Wikisource revisions/URLs and source hashes recorded per work in `provenance.json`. These are for authorized source acquisition and corpus reconstruction; a source URL alone is not a distribution grant.
4. **Model cache:** `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, downloaded to `models/hub/` or a separate `MODEL_ROOT`. It is not in the snapshot or Git.
5. **Do not distribute without further rights evidence:** raw source downloads, cached fulltext outside the committed Reader v4 input, the evaluated runtime release snapshot, the original evaluation dataset/live/review sheets with quotes, and detailed v3/v4 transformation and preflight logs. They remain in the recovery worktree; only their hashes and redacted summaries are in Git. `provenance.json` explicitly limits much of its existing approval to local Reader staging. Internal group use, exchange between members, and public GitHub distribution are distinct scopes. Do not include `.env`, keys, secrets, model cache, logs or intermediate snapshots.

No redistributable ZIP is produced while the distribution scope is unresolved. This does not affect local use of the validated snapshot. `provenance.json` records source URL/revision, author, licence notes, rights evidence and attribution; `public-evidence.json` records hashes and change counts. Detailed local logs `hyphen-transform-v3.json` and `reader-final-v4-transform.json` remain available in the recovery worktree. User reading acceptance is recorded in `reader-acceptance.json`; it does not extend rights.

## Receive, validate and activate

If using the prebuilt evaluated release after rights clearance, receive its complete directory out of band. On a fresh checkout, put it at `data/snapshots/local-rag-scope10-rc1/` and check the manifest hash against the value above and every file against `release-checksums.json`. Alternatively, a clean checkout can rebuild from its Git-tracked Reader v4 directory and the pinned E5 model with `pipeline/scripts/rebuild_scope10_from_handoff.py`, as shown in `README.md`. No P3-local source cache or earlier snapshot is needed for this route. Do not mix it with the original RC1 manifest (`rag=null`). Prepare the pinned E5 cache using the command in [DEPLOY.md](../../../documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5). Then run from the repository root:

```powershell
$env:PYTHONPATH = 'api;pipeline'
$env:SMARTLIBAI_LOCAL_CORE = 'true'
$env:SNAPSHOT_ROOT = (Resolve-Path data/snapshots).Path
$env:CONTROL_ROOT = Join-Path $PWD 'data/control/native-local'
$env:MODEL_ROOT = Join-Path $PWD 'models'
(Get-FileHash 'data/snapshots/local-rag-scope10-rc1/manifest.json' -Algorithm SHA256).Hash.ToLower()
& .\.venv\Scripts\python.exe -m ai_library.cli validate --snapshot local-rag-scope10-rc1
& .\.venv\Scripts\python.exe -m ai_library.cli activate --snapshot local-rag-scope10-rc1
```

Run the API as shown in [DEPLOY.md](../../../documents/DEPLOY.md#chạy-backend-local-trên-windows). For Docker local, use its `compose.core.local.yaml` procedure, set `$snapshotId='local-rag-scope10-rc1'`, and stage the verified release directory. For the standard Compose deployment, copy the verified snapshot under `data/snapshots/`, prepare `models/hub/`, then run `pipeline validate` and `pipeline activate` as documented. The runtime uses the manifest threshold; no environment override or Gemini call is needed for validation.

## Git-tracked build input

The four Reader v4 files now live in `data/snapshots/local-reader-scope10-v4/` in PR #44. Their byte sizes and hashes are in [reader-v4-checksums.json](reader-v4-checksums.json), totaling 17,369,519 bytes. Pass that directory to `pipeline/scripts/rebuild_scope10_from_handoff.py --reader-v4` as shown in [README.md](README.md#clean-checkout-rebuild-from-git-reader-v4). The script uses pinned local E5 and verifies output against the evaluated release payloads. Committing these bytes is a repository fact, not a new rights decision; retain source attribution and distribution review.

## Reproducibility boundary

A fresh remote checkout at PR HEAD `088e495bcef6251de0864fea2e71618eb60ad00f` rebuilt the snapshot from Git-tracked Reader v4 and the pinned E5 revision on 2026-12-05. SQLite integrity, 306 books/book vectors, 10 Reader works, 94 sections, 1,385 chunk vectors, 10 indexes and all 14 evaluated-release payload hashes passed. Local Catalog, Search, Recommendation, Reader and RAG readiness passed without a Gemini request. The new manifest differs from the frozen evaluation manifest only in build metadata; the release payloads and `rag=-1.0` match. Reconstruction directly from original pinned source pages was not rerun.
