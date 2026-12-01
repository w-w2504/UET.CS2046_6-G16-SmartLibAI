## Context

SPEC 15.1–15.2 defines pooled work-level Recommendation evaluation, separate
8/12 splits and comparison with TF-IDF/genre. The immutable v3 release has one
authorized official test run. This change consumes saved evidence, not reruns.

## Decisions

- Compare existing freeze, 21 data/code pins, receipt, authorization, ledger,
  metric output and snapshot hashes. Reuse label validators without evaluate,
  freeze or a new authorization.
- Derive report deltas from full-precision saved macro values and round only
  display tables. Show per-case aggregate metrics without per-book judgements,
  IDs, titles, summaries or evidence.
- Six wins/five losses/one tie against max(TF-IDF, genre) per case is diagnosis,
  not a deployed ensemble or comparison only with TF-IDF.
- Add a date-only, user-sourced P02 conditional decision separately. Do not
  invent P4/group signatures, times or human approval of the new report.
- Keep group acceptance pending and the change unarchived. Numerical baseline
  success does not waive original independent-review noncompliance.
- Public files contain aggregate results/methodology and non-content hashes.
  The historical Drive archive does not constitute full official v3 handoff;
  state that gap. Following explicit user authorization, upload the complete
  official evidence bundle to the verified restricted folder, preserve existing
  access and verify current-account download/hash without inventing peer access.

- Preserve the original C40 report/conditional record as historical evidence;
  describe protocol flexibility and the completed upload in separate addenda.
  Keep private Drive URLs in the internal handoff/Coreach record, not public Git.

## Validation

Verify 330/507 labels, 66/102 review samples, code/data hashes and one test-use
marker. Compare tables/deltas with saved metrics; run whitespace, git diff and
OpenSpec strict checks. No runtime code changes or backend rerun is required.
