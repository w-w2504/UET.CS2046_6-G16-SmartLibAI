## ADDED Requirements

### Requirement: Immutable evidence consumption
The C40 report SHALL consume frozen C31/C33 results and verify snapshot,
receipt, ledger, metric and code hashes without a new official metric run,
freeze or authorization.

#### Scenario: An evidence hash differs
- **WHEN** a required artifact is absent or differs from frozen evidence
- **THEN** dependent conclusions SHALL stop and identify the affected evidence instead of recreating it.

### Requirement: Comparable bounded reporting
The report SHALL show Precision@5 and nDCG@5 separately for dev/test,
full-precision-derived deltas against both baselines, per-case aggregate results
and limitations. Strongest macro baseline and per-case best baseline SHALL be
distinguished.

#### Scenario: Numerical criterion is satisfied
- **WHEN** E5 test macro nDCG is at least the strongest baseline on the fixed set
- **THEN** the report SHALL state numerical success only on that set without group acceptance or general quality claims.

### Requirement: Conditional protocol disclosure
The report SHALL disclose AI assistance, user confirmation, the 102-pair joint
review exception and original independent-review noncompliance. P02 conditional
acceptance SHALL be separate from team-lead/group acceptance.

#### Scenario: Group acceptance evidence is absent
- **WHEN** only the P02 report-preparation decision is available
- **THEN** group acceptance SHALL remain pending without fabricated identities or times.

### Requirement: Internal content protection
Public artifacts SHALL exclude real labels, book-level judgements, summaries,
evidence and internal release content. Internal handoff gaps SHALL be stated
without fabricated URLs or unsolicited uploads.

#### Scenario: Only historical releases have shared storage
- **WHEN** the history archive exists but full official evidence has no verified shared handoff
- **THEN** the report SHALL identify the missing handoff and direct reviewers to request access from P02.
