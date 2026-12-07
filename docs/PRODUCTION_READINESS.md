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

## Phase 3A: durable dispatch and idempotency (merged in PR #131; all six PR workflows passed)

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

## Phase 3B: local execution ownership and backup (merged in PR #132; all six PR workflows passed)

- Stable SHA-256 lock stripes use OS advisory file locks beside the canonical
  database path. Run and approval operations share ownership. Contention
  returns the persisted snapshot for execution or a conflict for approval.
  No timeout-based takeover; a process exit releases locks. Never delete
  lock files or replace the database while any executor is active.
- HELIXAGENT_MAX_BACKLOG defaults to 128 (1–10000). Transactional admission
  rejects excess dispatch work with 503 and Retry-After; existing idempotent
  submissions still resolve. This bounds queued/running dispatch records,
  not all stored records, waiting approvals, or disk bytes.
- SQLite online backup copies committed data including WAL state, validates
  database integrity, foreign keys and schema, and refuses to overwrite.
  Offline restoration quarantines every nonterminal run and clears dispatch
  while retaining history and idempotency records. Never blindly replay a
  backup: effects may have occurred after its snapshot.
- Process-exit regression writes and fsyncs an external marker, verifies a
  competitor cannot reconcile the live owner, then exits without a completion
  checkpoint. Recovery must fail closed without repeating the effect.

### Backup and restore runbook

Use a trusted local directory with restricted permissions and enough disk space.
Backups contain objectives, outputs and other sensitive checkpoint data.
Encrypt and retain them according to policy; no encryption or rotation is built in.

```bash
python -m agent.autonomy.backup backup data/helixagent_runs.db data/snapshot.db
python -m agent.autonomy.backup restore data/snapshot.db data/restored.db
```

Stop all executors before switching HELIXAGENT_RUN_DB to the restored file.
Check the original external systems and reconcile quarantined runs manually.
Never replace a live SQLite file or copy only its main file while WAL is active.
The command verifies a new destination; it is not a distributed disaster
recovery system. An older backup cannot deduplicate requests absent from it.

Local advisory ownership is not a distributed lease/fencing protocol. All
cooperating processes must use the same canonical path on a lock-capable local
filesystem, not NFS, hard-linked aliases or separate volumes. The deployment
contract remains single API process; cross-host scheduling, durable external
idempotency, and production HA remain outside this release. OS locks on
Windows are implemented but CI currently validates Linux only.

## Phase 4A: named principals and approval attribution (merged in PR #133; all six PR workflows passed)

- Optional HELIXAGENT_API_MODE=scoped reads HELIXAGENT_PRINCIPALS_JSON,
  a JSON array of up to 128 entries, each containing subject, role (client
  or operator), and sha256 (lowercase digest of a random bearer credential).
  Subjects and digests must be unique and at least one operator is required.
  Invalid configuration fails closed. Manage credentials outside Git.
- Named clients own their runs, cannot access another client's run even by
  ID, and cannot approve or resume. Named operators can access all runs,
  including historical unowned runs; operator accounts are fully trusted.
- Idempotency keys are namespaced by named subject. Local/shared-role modes
  retain their historical behavior for unowned runs, but cannot access named
  runs. Never switch a deployed service to local mode.
- The authenticated decision actor and UTC timestamp persist alongside the
  approval decision in the same checkpoint transaction. Existing records
  without attribution remain null; no identity is retroactively invented.
- Scoped metrics are operator-only. Health and readiness remain public.
- Synchronous prediction now persists dispatch and returns a retryable 503
  with run ID when ownership contention prevents completion. Poll that ID
  rather than blindly submitting a duplicate request.

Subject identifiers must never be reassigned to another person. Rotate token
digests while preserving the subject. Use independent high-entropy tokens
and TLS. This is static service credential authentication, not OIDC, a full
identity provider or hard multi-tenant isolation. Approval attribution is
checkpoint-local, not tamper-proof audit storage. Old JSON is compatible
when loaded by the new code; do not downgrade executors to older releases
that do not enforce ownership. Phase 4B provides explicit offline retention.

## Phase 4B: offline retention and audit export (merged in PR #134; all six PR workflows passed)

- Schema version 2 adds replay-prevention tombstones; migration preserves
  existing checkpoints and active idempotency records.
- Retention is dry-run by default, requires an explicit apply flag and a
  new audit file, and processes at most 500 old terminal checkpoints per
  batch. Pending, running, waiting-approval and queued records are excluded;
  locally owned rows are skipped. At least one day of history is retained.
- Retired idempotency keys are represented by SHA-256 digests of their
  original namespaced keys. Retries return HTTP 410 instead of recreating
  work, regardless of payload. Keys are not reusable; tombstones do not expire.
- JSON Lines export contains allowlisted run and approval metadata, not
  prompts, arguments, observations, errors, reasons or raw idempotency keys.
  It uses exclusive creation, restricted file permissions on POSIX and fsync.
  Phase 5 also requires parent-directory fsync before committing deletion;
  purge apply fails closed on platforms without POSIX directory fsync.

### Offline maintenance runbook

Stop the API and all executors before maintenance. Create a validated backup
in a trusted directory and review the applicable retention policy first.
Use new output paths on each invocation:

```bash
python -m agent.autonomy.retention export data/helixagent_runs.db --output audit.jsonl
python -m agent.autonomy.retention retention data/helixagent_runs.db --days 30 --limit 100
python -m agent.autonomy.retention retention data/helixagent_runs.db --days 30 --limit 100 --apply --output purge-candidates.jsonl
```

Purge archives record the eligible candidate set before deletion; check the
command's committed counts (eligible, purged, busy). An archive can exist even
if a database transaction fails, and must not be treated as proof of deletion.
Handle errors and incomplete export files manually. No automatic deletion runs.
Exported identifiers and tool names remain sensitive; encrypt, restrict and
retain audit files according to policy. Hashes are not secret or anonymous;
choose random idempotency keys. These are logical database deletes, not secure
erasure of SQLite pages, WAL, old backups or external telemetry. There is no
automatic disk compaction, tamper-proof logging or total storage quota.
Backups made before deletion can contain purged data or lack newer tombstones.
Do not downgrade to an older runtime that does not enforce this schema.

## Phase 5: Kubernetes reference deployment (merged in PR #135; all six PR workflows passed)

- Dedicated chart at deploy/helm/helixagent, fixed single replica and one worker,
  Recreate updates, persistent PVC, non-root restricted security, resource
  limits, startup/readiness/liveness probes, existing scoped credential Secret.
- ClusterIP service, restrictive ingress policy and deny-all egress.
- Enterprise CI includes a real disposable kind install/upgrade/rollback job
  that verifies persisted run identity and idempotency across pod replacement.
- Patch PR #134 review: sync archive directory before retention deletion commit.

See [Kubernetes reference runbook](KUBERNETES_REFERENCE.md) for limitations.
TLS termination and policy-capable networking are deployment prerequisites,
not implemented or verified by kind. No real cloud deployment, HA or external
network isolation claim. The historical Helm examples are unsupported.

## Phase 6: image and supply-chain security (merged in PR #136; all six PR workflows passed)

- Minimal API-specific requirements, explicit runtime source copies, updated
  OS packages, removed build/package installers and no bundled local data.
  Full development and Streamlit environments remain separate.
- Build once, verify non-root API/C++/readiness/prediction, scan the exact
  image with Trivy, retain full JSON findings, and block every critical
  finding and every high finding with an available fix. Invalid or
  mismatched reports fail closed. Vendor-unfixed high findings are retained
  for explicit maintainer review before a release tag is created.
- Source and image CycloneDX SBOMs are distinct. Tag workflow transfers
  a checksummed image archive, verifies image identity and policy, pushes
  only the validated image and verifies the registry digest/config ID.
  Publication of GitHub Release evidence follows image promotion.
- Historical rebuild workflow is disabled; no latest or minor floating
  alias is published. Digest is the immutable identity, not the tag.

This policy is not a claim of zero vulnerabilities. Review actual scan reports
and residual findings, including lower severity, before approval. Dependencies
are direct pins, not a hash-locked transitive resolution; base images and
third-party Actions are not all digest/SHA pinned. No signature, independent
provenance attestation or registry-enforced tag immutability is claimed.
If GHCR promotion succeeds but GitHub release fails, reconcile the recorded
digest; do not blindly rebuild or overwrite a published version.

## Phase 7: operational resilience (merged in PR #137; all six PR workflows passed)

- Closed-loop authenticated HTTP workload at 1/4/8 concurrency, 32 runs each,
  with completion latency percentiles, throughput and overload counts.
- Disposable container resource caps, forced kill/restart and checkpoint/replay
  verification. Functional CI gate requires successful completion; performance
  values are observed evidence, not guaranteed service levels.
- [Operations runbook](OPERATIONS.md) describes proposed SLOs, incident response,
  reproducibility and limitations.
- Address PR #136 review: derive smoke version from package metadata and refuse
  existing GitHub releases or GHCR manifests before promoting an image.

## Phase 8: release preparation (candidate, awaiting CI and maintainer approval)

[Release preparation evidence](RELEASE_PREPARATION.md) records actual main/PR
test, benchmark and vulnerability results. The release gate now additionally
compares exact high-severity residual finding identities against the
version-specific reviewed baseline; new/changed findings block promotion.
Approval and publication remain pending.

## Remaining release increments

- [ ] Distributed leases and external fencing (future architecture; not required
      for the single-host reference deployment).
- [ ] Phase 8: inspect final main-branch evidence, review residual vulnerabilities,
      obtain release approval, tag and verify publication.

No production deployment, distributed exactly-once guarantee, real cloud
validation or performance claim is made by this roadmap. Local Compose binds
ports to loopback and retains SQLite data in a named volume. Do not scale
the SQLite-backed API across workers or replicas.
