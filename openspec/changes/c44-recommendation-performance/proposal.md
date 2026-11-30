## Why

C44 needs a reproducible Recommendation/Similar API timing report under SPEC
N01. Existing C17 checks validate behavior through ASGI, not TCP performance.
C40 acceptance is independent and no official quality metric rerun is allowed.

## What Changes

- Add a configurable benchmark using real Uvicorn/TCP, fixed saved requests,
  five persistent client sessions, warm-up and complete per-attempt logs.
- Validate response contracts, source consistency, eligibility, work exclusions,
  ranks and reason/evidence against a same-snapshot reference outside timing.
- Report errors separately from valid-success percentiles; retain every attempt.
- Measure fresh application startup/readiness separately; stop only owned server.
- Record N01 gaps explicitly: current real corpus has 289 books, not 300;
  localhost timing is not a VM/production acceptance result.
- Optimize serving only after baseline/profile evidence identifies a bottleneck.
  Preserve security checks, semantics, frozen code/evidence and quality results.
- Based on the completed slow baseline/profile, bound Recommendation loader
  concurrency within its deadline and batch metadata reconstruction queries.
  Keep the full catalog validator, per-request integrity and seed preflight.
- Reuse bounded proof of SQL validation only after a fresh full catalog and
  manifest hash match; keep source metadata/connections/responses uncached and
  invalidate on changed bytes/snapshot/scope. Other catalog callers keep defaults.

## Capabilities

### New Capabilities
- `recommendation-api-performance`: reproducible, validated TCP timing and scoped N01 reporting.

### Modified Capabilities
Recommendation loading admission/query cost changes; public response semantics
remain unchanged and must match the pre-existing functional reference.

## Impact

Benchmark script, synthetic tool tests, C44 documentation and README link.
Internal requests and reports stay in ignored data/reports. No C36/C48,
commit/push, data upload or C40 metric run.
