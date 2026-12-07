# Operational reliability and performance

## Evidence and proposed objectives

The API is a single-worker SQLite reference deployment, not an HA service.
The deterministic planner is not an LLM and the HTTP workload excludes external
providers. Enterprise CI builds a disposable image, caps it at 2 vCPU, 1 GiB
memory and 128 PIDs, warms four requests, then submits 32 distinct logical runs
each at concurrency 1, 4 and 8. Every logical run must reach completed with one
tool call and correct owner. Retryable 503 submissions reuse their key; accepted
runs are polled, not recreated. The 45-second per-run deadline is a test guard,
not an SLA. A closed-loop test does not establish sustained arrival capacity.

The JSON artifact records observed completed runs/sec, acceptance p95,
completion p50/p95/p99, overload responses, elapsed time and environment.
Polling intervals are included. The Docker stats snapshot is post-workload,
not peak RSS or CPU. A forced container kill after completion and restart with
the same volume verifies all 96 checkpoint IDs and sampled idempotent replays.
Separate process-exit and external-marker tests cover interruption during a
side effect. This test does not simulate node loss, corrupt disks or lost volumes.

Proposed operational objectives (not validated production SLOs):
- Availability: 99.9% of eligible authenticated requests successful over 30 days.
  Count 5xx and overload rejection, exclude invalid requests; define workload
  envelope and denominator before adopting this target.
- Completion: 99% of accepted deterministic runs reach completed within 5 seconds
  under an agreed workload envelope. Measure submission-to-terminal separately
  from HTTP response time; failed runs count against the objective.
- Recovery: target restoration of service within 5 minutes for same-host process
  loss; measure readiness and backlog recovery separately. No RPO claim for
  hardware failure or restoring an older backup.

CI gates functional completion, ownership and replay invariants, not these
latency or availability targets. Use actual evidence before setting thresholds.

## Incident response

1. Check liveness /health and checkpoint readability /ready. Do not treat
   readiness as proof of write capacity or valid authentication.
2. Inspect admitted execution gauge, rejected admission counter and HTTP
   metrics. If saturated, reduce request rate; clients use bounded backoff
   and reuse idempotency keys. Poll known run IDs rather than blindly retry.
3. On an interrupted RUNNING run, reconcile external effects before creating
   replacement work. Never replay ambiguous writes or force-remove lock files.
4. For storage failure, stop executors, preserve database/WAL and use the
   validated backup/restore procedure. Quarantine restored nonterminal runs.
5. For deployment failure, use only schema-compatible rollback. For
   credential exposure, rotate the digest without reassigning the subject.
   Treat checkpoints, audit files and backups as sensitive.
6. Preserve sanitized incident evidence and review residual vulnerabilities;
   do not disclose prompts, raw credentials or private outputs.

## Reproduction

From a trusted checkout, with Docker and Python available:

```bash
docker build -t helixagent-local-bench .
bash scripts/http_resilience_smoke.sh helixagent-local-bench http-evidence
```

The script binds localhost:18082 and creates a disposable volume; it does
not use an existing database. Run on an isolated machine with that port free.
Inspect the actual JSON files, not invented baseline numbers.
