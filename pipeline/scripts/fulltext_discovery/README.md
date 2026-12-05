# Fulltext discovery CLI

Run from the repository root with the project Python environment. Set `PYTHONPATH` to the repository's `pipeline` directory so the existing `ai_library.text_utils` module is used. The commands below document historical source acquisition; using the handed-off release snapshot does not require rerunning discovery.

```powershell
$env:PYTHONPATH = 'pipeline'
$python = '.\.venv\Scripts\python.exe'
$base = (Resolve-Path '.').Path
& $python "$base\pipeline\scripts\fulltext_discovery\cli.py" --catalog "$base\data\reports\reader-reselection\catalog-306.json" --sqlite "$base\data\snapshots\local-core-v2\catalog.sqlite" --output "$base\data\reports\fulltext-discovery" --dry-run
& $python "$base\pipeline\scripts\fulltext_discovery\cli.py" --catalog "$base\data\reports\reader-reselection\catalog-306.json" --sqlite "$base\data\snapshots\local-core-v2\catalog.sqlite" --output "$base\data\reports\fulltext-discovery" --delay 2.5 --inspect-limit 55 --epub-limit 12
& $python "$base\pipeline\scripts\fulltext_discovery\deep_preflight.py" --input "$base\data\reports\fulltext-discovery\candidates.jsonl" --output "$base\data\reports\fulltext-discovery\deep" --max-pages 45 --delay 2.5
```

The CLI caches each response by request URL and verifies SHA-256 before reuse. Resume by running the same command. Use `--offline` to regenerate outputs from cache without network traffic. `--dry-run` validates inputs and prints the planned scope without creating output files. The work-level pass uses the public `van-hoc.pages.dev` index and Wikisource MediaWiki author-page API; deep preflight follows a bounded number of linked Wikisource chapters. Requests have a delay, timeout and limited retries. HTTP 429 is reported; the CLI does not bypass access controls.

Outputs: `candidates.jsonl`, `ranked_candidates.csv`, `source_manifest.json`, `quality_report.json`, `blocked_candidates.json`, `SUMMARY.md`, and optional `deep/deep_preflight.json` and chapter source cache. `READY_FOR_VERIFICATION` means only that the source should receive independent edition, rights and fidelity review. It never authorizes import. No snapshot, book vector or FAISS index is modified by these commands.
