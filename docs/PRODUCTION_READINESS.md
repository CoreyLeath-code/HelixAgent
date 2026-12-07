# Production-readiness roadmap

The v1.2.0 candidate is a single-tenant, single-process reference deployment.
The existing deterministic planner is not a model-provider-backed agent.
Do not expose the local development mode to untrusted networks.

## Phase 1: execution and API safety (candidate, awaiting CI)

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
no automatic startup recovery or durable background queue.

### Validation

Run pytest, the existing Python 3.10/3.11 matrix and container/release checks.
Inspect actual CI results, coverage, CodeQL, secret scanning, dependency and
Trivy reports; a report-only scan passing is not proof of zero findings.

## Remaining release increments

- [ ] Phase 2: bounded admission and tool-executor lifecycle; strict input/output size limits.
- [ ] Phase 3: persistent queue, leases, idempotency keys, checkpoint schema migrations,
      database backup/restore and crash tests using separate processes.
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
