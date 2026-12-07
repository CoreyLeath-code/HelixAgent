# Production-readiness roadmap

The v1.2.0 candidate is a single-tenant, single-process reference deployment.
The existing deterministic planner is not a model-provider-backed agent.
Do not expose the local development mode to untrusted networks.

## Phase 1: execution and API safety (merged in PR #129; all six PR workflows passed)

- Persist RUNNING task and consumed budgets before tool invocation.
- On explicit reconciliation, fail closed if the durable run was RUNNING.
  This conservative policy also covers older ambiguous checkpoints.
- Never automatically retry write/destructive handlers after an exception or
  timeout. A Python thread timeout does not cancel the external operation.
- Only the current undecided approval is accepted; waiting runs are unchanged.
- Bounded lock stripes prevent growth with the number of submitted/unknown IDs.
- Blocking service operations run in FastAPI's worker threads, not the async loop.
- Protected mode separates client access from operator approval/reconciliation.
- Readiness checks SQLite table readability; it does not prove write capacity.

### Protected operation

Generate two independent random bearer tokens outside the repository, store
them in a secret manager and configure the following environment variables
with their lowercase SHA-256 digests (not the bearer tokens):

- HELIXAGENT_API_MODE=protected
- HELIXAGENT_CLIENT_KEY_SHA256
- HELIXAGENT_OPERATOR_KEY_SHA256

Clients may submit/read runs, predict and scrape metrics. Operators may also
approve and reconcile. Credentials are shared roles, not individual identities;
every authorized client can read every run. Use TLS at a trusted proxy and
restrict network exposure; never log bearer headers or store raw tokens in Git.
Invalid protected configuration returns 503 on protected routes. Health and
readiness endpoints remain public for probes, and OpenAPI remains public.
The default local mode preserves existing development clients and is unsafe
for an exposed service.

Use POST /runs/{id}/resume as operator for a pending run after a restart.
A RUNNING checkpoint becomes a terminal failure with a reconciliation message;
it is not replayed. A waiting approval or terminal checkpoint remains unchanged.
Inspect external systems before deciding to submit a replacement run. There is
no automatic replay of interrupted tool calls. Phase 3A introduces durable dispatch for newly queued API runs.

### Validation

Run pytest, the existing Python 3.10/3.11 matrix and container/release checks.
Inspect actual CI results, coverage, CodeQL, secret scanning, dependency and
Trivy reports; a report-only scan passing is not proof of zero findings.

## Phase 2: bounded resource management (merged in PR #130; all six PR workflows passed)

- HELIXAGENT_API_CAPACITY defaults to 8 concurrent admitted mutating API
  operations, configurable from 1 to 32. Excess calls receive 503 with
  Retry-After: 1 before run creation or approval mutation. Background
  execution retains its reservation through response completion.
- HELIXAGENT_TOOL_WORKERS defaults to 4 workers per registry, configurable
  from 1 to 32. No unbounded tool queue; a timed-out handler holds capacity
  until it actually returns. Explicit registry close stops new submissions.
- POST request bodies are bounded to 32 KiB including streamed bodies.
  Tool output must be finite JSON, at most 64 KiB encoded by default.
- Prometheus admission gauge and rejection counter have no user labels.

These are admission and serialization bounds, not a hard process-memory
limit or a distributed scheduler. Handler code may allocate before returning,
may continue after timeout, and may delay interpreter shutdown. Each registry
has its own pool; the API uses one registry per process. Configure ingress
request deadlines, connection limits, and OS resource limits separately.
Stored runs are not yet subject to retention; aggregate storage can grow.
No real throughput, latency or availability claim is made.

## Phase 3A: durable dispatch and idempotency (candidate, awaiting CI)

- Checkpoint creation, dispatch insertion and optional idempotency record are
  committed atomically in SQLite. Approved API tasks are re-enqueued atomically.
- POST /runs accepts optional Idempotency-Key (1–128 ASCII letters, digits,
  dots, underscores, colons or hyphens). Same key and effective request returns
  the existing run; a different objective or budget returns HTTP 409. The key
  namespace is shared across this single tenant; records do not expire yet.
- The API lifespan starts one recovery worker which polls durable dispatch.
  Existing response background execution is a fast path using the same
  runtime locks and admission controls. Completed, failed and waiting runs
  leave dispatch atomically. A persisted RUNNING checkpoint fails closed.
- Schema version 1 migrates legacy version-zero SQLite databases without
  silently enqueuing historical runs. Unknown database versions are rejected.
- Separate-process exit tests cover durable acceptance and ambiguous RUNNING
  checkpoint recovery. They are not a real external side-effect crash test.

Do not run multiple API processes or independent workers against this DB.
SQLite serializes submission deduplication but execution is guarded only by
in-process locks. The FIFO snapshot is not a claim, lease, or fairness
guarantee. Graceful worker shutdown waits up to five seconds; running tool
threads may outlive this interval. Queue and idempotency storage can grow;
storage quotas and retention remain necessary. Keep a verified backup
before upgrading. No automatic rollback of the migration is provided.

## Remaining release increments

- [ ] Phase 3B: fenced execution ownership/leases, backup and restore,
      bounded durable backlog and explicit crash-at-side-effect validation.
- [ ] Phase 4: per-user run ownership, scoped identities, approval audit and retention.
- [ ] Phase 5: single-replica persistent-volume Helm contract, private network, TLS,
      resource limits and real disposable-cluster verification; legacy charts are examples.
- [ ] Phase 6: minimal runtime dependencies, image SBOM and enforced vulnerability policy,
      exact scanned-image promotion and immutable digests.
- [ ] Phase 7: reproducible concurrency/fault benchmarks, SLOs and operations runbooks.

No production deployment, distributed exactly-once guarantee, real cloud
validation or performance claim is made by this roadmap. Local Compose binds
ports to loopback and retains SQLite data in a named volume. Do not scale
the SQLite-backed API across workers or replicas.
