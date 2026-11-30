## 1. Survey and tooling

- [x] 1.1 Read SPEC N01, C09/C13/C17/C23, snapshot lifecycle, readiness/deadline and existing integration tooling.
- [x] 1.2 Identify actual 289-book source and five-session/100-request/ten-warm-up requirements; keep N01 300-book gap explicit.
- [x] 1.3 Add configurable TCP benchmark and synthetic tests; no backend optimization before baseline.
- [x] 1.4 Complete baseline with health, request validation, hashes and startup timing; retain all 15 slow cases.

## 2. Evidence-led decisions

- [x] 2.1 Profile loader/SQLite costs; add deadline-aware load gate, metadata batching and bounded hash-bound SQL validation proofs. No response/data cache or default Search/C25 policy change.
- [x] 2.2 Retain two unsuccessful intermediate TCP runs; final 15-case run has 1500 measured/150 warm requests, zero failures/timeouts and P95 <=1s on 289 books. Check all 120 statistic groups, reference hashes and source/quality bytes.
- [x] 2.3 Write documents/C44.md with environment, all four runs, tables and P1 instructions; full N01 remains pending.

## 3. Checks and handoff

- [x] 3.1 26 C44 tests and full backend/pipeline: 770 passed, no failures/skips, four subtests; pip check, diff/whitespace and strict validation passed.
- [x] 3.2 Verify all four owned servers stopped and port free; protect 51 quality files and preserve user processes/changes.
- [x] 3.3 Prepare English PR title and Vietnamese PR/Coreach handoff in ignored c44-handoff-20261129; no commit/push/upload.
- [ ] 3.4 P1 executes an independent cross-test and supplies evidence.
- [ ] 3.5 Meet 300-book and agreed VM acceptance conditions (SPEC TEAM-07) before claiming full N01.

Items 3.4–3.5 and 4.4–4.6 remain acceptance follow-ups. They do not block
opening a review PR for completed code/tooling/tests; do not present that PR
as full N01/C44 acceptance.

## 4. N01 recheck — waiting for inputs

- [x] 4.1 Fetch remote refs; inspect local/generated/remote manifests, P3/P4 handoff PRs and shared folder. No synchronized 300-book serving corpus located; PR20 has 294 metadata/289 embedded, PR22 r8 has 289/286 eligible. PR32 also leaves 300-book N01 pending.
- [x] 4.2 Record user's explicit confirmation that group counting rules are not finalized; do not choose total/eligible or per-session counts on the group's behalf.
- [x] 4.3 Add raw-sample endpoint aggregation and overlap timestamps/peak; tool tests 15 passed. Preserve all previous measured reports; no HTTP/quality rerun.
- [ ] 4.4 Receive and verify real synchronized 300-book P3/P4 corpus/provenance; do not duplicate records/vectors.
- [ ] 4.5 Obtain group decision on total versus eligible, request/warm-up count scope and endpoint/workload distribution.
- [ ] 4.6 Run accepted HTTP protocol after readiness, pool raw timing per endpoint and report all failures without averaging case percentiles.

## 5. Pre-merge clarification

- [x] 5.1 Distinguish old five-client runner configuration from timestamp evidence; new two-case HTTP diagnostic demonstrates five overlapping clients without certifying N01.
- [x] 5.2 Review proof binding/invalidation/concurrency; add regression for concurrent initial load, failed preflight, manifest byte changes and directory isolation.
- [x] 5.3 Fix original-deadline propagation into manifest/SQL validation; test timeout does not publish proof.
- [x] 5.4 Bound the fifteen matching response hashes to tested inputs; retain N01 follow-ups here and keep the local P02/C40 checklist outside the C44 PR.
- [x] 5.5 After the deadline fix: focused tests 33 passed; backend/pipeline 777 passed, zero failures/skips, four subtests, one existing warning. Pass pip/diff and strict C40/C44 validation; protected quality bytes unchanged. N01 and group C40 acceptance remain open.
- [x] 5.6 Update from develop PR #32 (f973420), preserve local evaluation/C40 work, and rerun backend/pipeline: 780 passed, zero failures/skips, four subtests and one existing warning. Prepare C44-only 14-file PR; leave N01 acceptance open.
