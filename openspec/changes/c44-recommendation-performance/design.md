## Context

SPEC N01 requires Recommendation P95 <=1 second after model loading, on 300
books with five simultaneous sessions, 100 requests after ten warm-ups and
result cache disabled. API deadline remains ten seconds. Current P4 snapshot
contains 289 books and 286 eligible; do not invent extra real records.

## Decisions

- Benchmark each fixed scenario with 100 measured requests after ten warm-ups
  and five sessions. This per-scenario grouping is an additional measurement
  choice, stronger than a single pooled 100-request run; do not call it extra SPEC.
- Use one Uvicorn worker, real TCP and no retries. Time through HTTP body read
  and client JSON decode; validate outside timing. Keep connection reuse and
  OS/file caches as normal warm behavior, never introduce result cache.
- Percentiles use nearest rank ceil(p*n)-1; median averages middle pair. Report
  successful validated responses and all attempts separately without discarding
  outliers or counting fast errors as successful latency.
- Reuse source loader and response builder for a functional reference; compare
  SQL eligibility independently. Benchmark is not an independent algorithm or
  quality metric assessment. Fixed requests/reports remain private.
- Record startup-to-ready separately; it is application cold start with possible
  warm OS caches, not a hardware cold boot. Keep readiness and hash checks.
- Only owned child processes may be stopped. Explicit loopback port must be free.
- Preserve five frozen code groups and all quality records. Avoid refactoring
  if baseline already meets target without an observed bug.

## Observed bottleneck and minimal repair

The initial five-session TCP baseline exceeded one second in every case.
cProfile on three direct service calls attributed 0.344/0.348 seconds to the
loader, with 5,331 CatalogHandle.rows calls. A diagnostic serialized trial
improved concurrent service wall time with identical response hashes. Direct
profiles are diagnostic only, not N01 latency samples.

Add a Recommendation-only load gate; queue waiting consumes the original
deadline and finally releases the gate even when seed validation fails. Do not
cache data/results or change Search/Catalog. The initial gate-only TCP run
improved latency but remained over target; retain it rather than hiding it.

Batch reconstruction of authors and genre/topic codes after CatalogHandle has
fully validated them. Reconstruction needs five bounded SQL reads rather than
3*N+3, preserving author order and BINARY label order. Catalog validation,
eligibility, hash/content_hash checks, snapshot pinning and FAISS scoring remain
unchanged. Compare BookSummary/topics with the existing catalog reference.

Gate/batch-only HTTP runs still narrowly exceeded one second and remain in the
evidence. Add a four-token, thread-safe catalog-validation proof cache, opt-in
only for Recommendation. Every request still validates the manifest and hashes
the full SQLite bytes; tokens bind resolved directory, snapshot, demo/AI flags,
exact manifest hash and catalog hash. Only a successful complete source load
records a proof, and exit rechecks bytes. Changed rights/metadata/schema/manifest
invalidate the token; missing/corrupt files fail closed. Metadata, connections,
vectors and responses are never cached here. C14/FAISS/mapping/content hashes and
seed validation continue each request. Default C25/Search/Reader callers still
perform full SQL validation. Regression covers mutation isolation, rights changes,
corruption after warm-up, active/snapshot switching and validation-scope binding.

## Validation

Pre-merge review found that catalog validation previously reset its ten-second
budget after load admission. Forward the original absolute deadline through
SnapshotService to manifest/SQL validation and proof publication. Timeout never
publishes a proof. Gate waiting and subsequent validation share one budget;
native calls remain cooperatively bounded rather than forcibly interrupted.

Five clients/thread-pool/barrier demonstrate the old runner configuration;
old CSV has no interval timestamps. A new two-case real HTTP diagnostic records
five overlapping requests for both endpoints. It does not retroactively prove
old-run overlap or certify N01. Regression load overlapped the diagnostic tail;
do not use its timing for performance comparison. Fifteen matching response
hashes establish equivalence only for those tested requests, not all inputs.

Synthetic tests protect percentile math, error accounting, dynamic request
generation and response checks. Run real TCP baseline/final measurements, keep
source hashes and protected C40 bytes unchanged, validate OpenSpec/whitespace.
P1 cross-test, 300-book corpus and VM measurement remain separate acceptance.
