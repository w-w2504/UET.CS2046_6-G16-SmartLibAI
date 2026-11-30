## Context

SPEC 6, 13.5–13.6, N07 and E2E-02/03/04 define the Recommendation UX contract.
The current C27 implementation persists inputs, not results or running requests.
Similar inputs are temporary URL state, separate from stored preferences.

## Decisions

- Reuse the existing Python Playwright/Edge toolchain and C27 fixtures. No npm
  test framework, production dependency or API contract change.
- Use real Vite/proxy/Uvicorn/FAISS journeys and explicitly intercepted edge
  cases separately. Never describe viewport emulation as physical mobile testing.
- Record video and screenshots only under ignored data/reports. Synthetic
  fixtures cover duplicate editions, unavailable storage, retired/changed snapshots
  and stale replies; do not mutate source data to construct these cases.
- Check history on both 390 and 1280 widths, with fresh-tab-without-opener scope.
  Do not impose cross-tab synchronization, persisted results or an unrequested
  Recommendation scroll restoration policy. Main navigation focus is checked.
- Preserve remove-button width using non-shrinking, non-wrapping button text;
  let long titles wrap. Reproduce with a synthetic long title before changing CSS.

## Risks and validation

Headless Edge and emulated viewports do not cover devices, other engines,
screen readers or deployed reverse proxies. Video needs Playwright FFmpeg;
install the binary in an ignored project cache, not in public artifacts.
P3 independent cross-test remains open until actual evidence is returned.
Build includes TypeScript; no lint/npm test script exists. Run the C27 browser
regressions and Search/Catalog smoke tests; do not rerun quality metrics.
