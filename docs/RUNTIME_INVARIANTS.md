# Runtime invariants and evidence boundary

## Verified runtime classification

HelixAgent is a deterministic rule-based planner with a typed Planner protocol. The runtime does not call an LLM provider. RuleBasedPlanner in agent/autonomy/planning.py maps objective keywords to typed tasks; a future model-backed planner must satisfy the same protocol and cannot bypass budgets, approvals, or persistence.

## Enforced invariants

| Invariant | Enforcement point | Test evidence |
| --- | --- | --- |
| Terminal runs are idempotent | AutonomousRuntime.run returns persisted completed or failed runs unchanged | terminal-run regression test |
| Unknown tools fail as persisted run failures | registry lookup is normalized at the runtime boundary | unknown-tool contract test |
| Side-effecting tools require approval | risk gate runs before tool execution | approval and denial tests |
| Tool and iteration budgets fail closed | loop guard precedes execution | budget test |
| Retries are bounded per read-only task | risk and attempts are checked before retry | fault-injection test |
| Tool timeouts return control | registry uses a bounded future wait | timeout test |
| Checkpoints preserve run identity | SQLite stores the full typed run by stable ID | checkpoint tests |
| Vector fallback has defined semantics | Python cosine validates dimension and defines zero-vector result as 0.0 | property and fallback tests |

These are single-process SQLite semantics. They do not establish exactly-once external side effects, distributed leases, cross-process scheduling, or horizontal-concurrency safety.

## Checkpoint format

The current store persists Pydantic JSON for AgentRun in SQLite. The database now has an explicit SQLite user_version (2); legacy version-zero and version-one databases migrate transactionally and unknown versions are rejected. Individual JSON checkpoints still have no per-row schema version.

Dispatch intent and consumed budgets are persisted before invoking a handler. A surviving RUNNING checkpoint is reconciled to failed without replay. Side-effecting handlers are never automatically retried after failure or timeout; timeouts do not cancel running threads. See `tests/test_recovery_safety.py` and [production-readiness](PRODUCTION_READINESS.md).

Phase 3A queues newly accepted API runs transactionally, and an API lifespan worker reconciles them after restart. This does not implement cross-process execution ownership or distributed leases.

Phase 3B adds local advisory execution ownership for run and approval operations. Contending runtime calls cannot reconcile a live owner. This is not a distributed lease, and direct low-level store writes are trusted internal operations. Backup restore quarantines nonterminal work rather than replaying uncertain effects.

Phase 4B preserves hashed idempotency tombstones when offline retention removes eligible terminal checkpoints; retrying a retired key fails rather than scheduling a new run. The audit export is allowlisted, not immutable or tamper-proof.
