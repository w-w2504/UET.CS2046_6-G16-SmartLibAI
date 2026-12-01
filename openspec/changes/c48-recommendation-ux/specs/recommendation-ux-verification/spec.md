## ADDED Requirements

### Requirement: Separate real and intercepted browser evidence
C48 SHALL verify Recommendation/Similar using real API journeys and clearly
identify synthetic or intercepted scenarios, browser version and viewport.

#### Scenario: Source data lacks duplicate editions
- **WHEN** checking duplicate-work selection
- **THEN** the test SHALL use a synthetic fixture without changing real sources.

### Requirement: Preserve history inputs without stale results
History navigation SHALL preserve the required seed, hidden, filter and snapshot
inputs without restoring stale results/loading or overwriting saved preferences
with temporary Similar state.

#### Scenario: Leave Similar results and navigate Back and Forward
- **WHEN** a user opens a result, returns, advances and reloads
- **THEN** temporary inputs SHALL remain tied to their URL and snapshot, while
  saved preferences remain unchanged.

### Requirement: Readable mobile seed actions
The Recommendation seed remove button SHALL remain readable on one line with
long titles at supported viewports; title wrapping SHALL not cause overflow.

#### Scenario: A selected synthetic title is very long
- **WHEN** viewing it at 390 pixels width
- **THEN** the remove text SHALL remain on one line with a usable hit target.

### Requirement: Honest cross-test handoff
The report SHALL include reproducible steps and a P3 checklist with unfilled
results until P3 supplies evidence. Private book content SHALL remain outside Git.

#### Scenario: Local browser checks pass but P3 has not tested
- **WHEN** reporting C48 status
- **THEN** local results SHALL be scoped and P3 cross-testing SHALL remain open,
  without declaring full E2E or N01 acceptance.
