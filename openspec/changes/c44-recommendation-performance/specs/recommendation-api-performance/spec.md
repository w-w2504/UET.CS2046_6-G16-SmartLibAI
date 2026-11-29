## ADDED Requirements

### Requirement: Validated TCP measurements
The benchmark SHALL measure real Recommendation/Similar HTTP requests with
configurable URL, snapshot, request set, sample count, warm-up and concurrency.
Only contract-valid 200 responses SHALL count as successful latency samples.

#### Scenario: A fast request returns an error
- **WHEN** an HTTP error, timeout or invalid response occurs
- **THEN** the attempt SHALL remain logged and count as failure separately from successful-response percentiles.

### Requirement: Explicit N01 conditions
Reports SHALL state actual corpus size, workers, environment and load settings,
and compare P95 with one second without silently waiving the 300-book condition
or presenting localhost timing as VM acceptance.

#### Scenario: Real corpus is smaller than 300 books
- **WHEN** timing uses the current 289-book snapshot
- **THEN** the report SHALL limit conclusions to that local load and leave full N01 acceptance pending.

### Requirement: Reproducibility and immutable sources
The benchmark SHALL save fixed requests, all timing attempts and before/after
source hashes without quality labels or changes to snapshot rights, frozen
evaluation code, freeze or test-use records.

#### Scenario: A rerun is requested
- **WHEN** P1 reuses a saved request set
- **THEN** a new output directory SHALL be required and prior evidence SHALL not be overwritten.

### Requirement: Owned server cleanup
The tool SHALL separate startup/readiness from warm timing and stop only a
Uvicorn process it started, including on failure.

#### Scenario: The chosen port is already occupied
- **WHEN** managed-server mode detects an existing listener
- **THEN** the tool SHALL refuse to reuse or terminate that listener.

### Requirement: Hash-bound validation proof reuse
Recommendation MAY reuse successful SQL validation proof only after freshly
verifying full catalog and manifest bytes for the same resolved directory,
snapshot and validation scope. The proof cache SHALL be bounded and thread-safe;
it SHALL NOT cache mutable data, connections, vectors or responses. Non-opt-in
callers SHALL retain full validation. FAISS integrity and request validation
SHALL remain active per request.

#### Scenario: Rights or active snapshot changes after warm-up
- **WHEN** content hashes, manifest, resolved snapshot or validation scope differ
- **THEN** prior proof SHALL not qualify, and the new source SHALL be validated or fail closed.

#### Scenario: Caller mutates previously returned data
- **WHEN** a caller modifies a returned metadata object or copied vector
- **THEN** later calls SHALL obtain unaffected data from the current validated source.
