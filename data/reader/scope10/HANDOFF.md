# Scope10 snapshot handoff

## What is available

The local release copy is `data/release/scope10/local-rag-scope10-rc1/` (Git ignored, 19,882,135 bytes). It reuses every catalog, prompt and FAISS artifact from RC1; only `manifest.json` differs. Its SHA-256 is `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`, exactly the manifest used by the frozen evaluation stack. `thresholds.rag=-1.0`; `thresholds.search=0.75`. The original RC1 under `data/snapshots/` is unchanged. `release-checksums.json` lists every file, size and checksum. The book index SHA-256 remains `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`.

The snapshot includes `catalog.sqlite`, `manifest.json`, `books.faiss`, ten `chunks/*.faiss` indexes and their `*.jsonl` mappings, and `rag_vi_v1.txt`. It has 306 catalog books and book vectors, 10 accepted fulltext works, 94 Reader sections and 1,385 RAG vectors. Keep the directory name `local-rag-scope10-rc1`: the SQLite records and mappings use that immutable ID. Use a separate snapshot root while both the original RC1 and release copy exist on one machine.

## Distribution categories

1. **Git:** code, SPEC, provenance/rights notes, quote-free transformation/evaluation summaries (`public-evidence.json`, `rag_eval_public_*`), protocol, metrics, `release-checksums.json` and these instructions. The original frozen evaluation dataset hash remains visible without publishing its quoted passages.
2. **Runtime handoff after rights clearance:** the 19.9 MB snapshot directory, transferred separately and verified against `release-checksums.json`. It is not in Git and needs no embedding or FAISS rebuild. Existing P4 practice committed `reader-demo-v1/catalog.sqlite` while keeping `chapters.jsonl` local and allowing `--restore-chapters-from`; that historical local demo decision does not grant public distribution rights for this scope10 copy.
3. **Pinned source download:** six Wikisource revisions/URLs and source hashes recorded per work in `provenance.json`. These are for authorized source acquisition and corpus reconstruction; a source URL alone is not a distribution grant.
4. **Model cache:** `intfloat/multilingual-e5-small` revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, downloaded to `models/hub/` or a separate `MODEL_ROOT`. It is not in the snapshot or Git.
5. **Do not distribute without further rights evidence:** raw source downloads, cached fulltext, the runtime snapshot, the original evaluation dataset/live/review sheets with quotes, and detailed v3/v4 transformation and preflight logs. They remain in the recovery worktree; only their hashes and redacted summaries are in Git. `provenance.json` explicitly limits much of its existing approval to local Reader staging. Internal group use, exchange between members, and public GitHub distribution are distinct scopes. Do not include `.env`, keys, secrets, model cache, logs or intermediate snapshots.

No redistributable ZIP is produced while the distribution scope is unresolved. This does not affect local use of the validated snapshot. `provenance.json` records source URL/revision, author, licence notes, rights evidence and attribution; `public-evidence.json` records hashes and change counts. Detailed local logs `hyphen-transform-v3.json` and `reader-final-v4-transform.json` remain available in the recovery worktree. User reading acceptance is recorded in `reader-acceptance.json`; it does not extend rights.

## Receive, validate and activate

After rights clearance, receive the complete release directory out of band. On a fresh checkout, put it at `data/snapshots/local-rag-scope10-rc1/` and check the manifest hash against the value above and every file against `release-checksums.json`. If a full snapshot cannot be transferred, an authorized team member must acquire the pinned source revisions/cache noted in `provenance.json` and execute the existing lineage commands in `README.md`; a clean checkout alone cannot produce the accepted release. Do not mix it with the original RC1 manifest (`rag=null`). Prepare the pinned E5 cache using the command in [DEPLOY.md](../../../documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5). Then run from the repository root:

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

## Build-input handoff

For a rebuild rather than a runtime copy, transfer the validated `local-reader-scope10-v4` directory through an authorized channel. Its four files and checksums are in [reader-v4-checksums.json](reader-v4-checksums.json), totaling 17,369,519 bytes. No machine-specific path is required: pass the received directory to `pipeline/scripts/rebuild_scope10_from_handoff.py --reader-v4` as shown in [README.md](README.md#portable-rebuild-from-a-verified-reader-v4-handoff). The script uses the pinned local E5 model and verifies the output against the evaluated release payloads. This is a build-input handoff, not approval to publish fulltext or snapshot bytes on GitHub.

## Reproducibility boundary

Use of the handed-off snapshot was checked in an independent snapshot root with the project validator, SQLite integrity, all 14 manifest file hashes, counts and exact equality to the evaluated manifest. A clean checkout at PR HEAD `bc43bb0` was rebuilt using only the authorized Reader v4 handoff and pinned E5 model: 306 books/vectors, ten Reader works, 94 sections, 1,385 chunk vectors and ten indexes passed validation. All 14 payload hashes matched the evaluated release; the manifest differs only in build timestamp, code commit and accepted-core manifest hash. Local API Search, Recommendation, Reader and RAG readiness passed. Git-only reproduction remains unavailable until the Reader v4 bytes have an approved distribution path. Reconstruction directly from the original pinned sources was not run. Team members can serve the snapshot without repeating discovery, corpus recovery or embedding.
