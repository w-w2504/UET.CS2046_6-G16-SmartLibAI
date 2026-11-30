## Why

C48 needs current browser evidence for Recommendation/Similar on mobile and
desktop, especially history navigation and state isolation, after C27/C44.
Quality evaluation and N01 acceptance remain separate.

## What Changes

- Reuse C27 Playwright fixtures and real API journeys; add video evidence,
  history/temporary-state tests, breakpoint checks and the Search integration point.
- Fix the reproduced long-title seed remove button wrapping on mobile, with
  a synthetic regression. Do not redesign or change API/ranking/rights.
- Document actual checks, private evidence, limitations and an unfilled P3
  cross-test checklist. No upload or invented reviewer confirmation.

## Capabilities

### New Capabilities
- `recommendation-ux-verification`: scoped browser UX verification and handoff.

### Modified Capabilities

None.

## Impact

Recommendation seed-chip CSS, one browser test runner, public-safe documentation
and this change. Private screenshots/videos/replies stay in ignored reports.
Frozen quality evidence/code, C40 and existing user work are preserved.
