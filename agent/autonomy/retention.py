"""Offline, explicit checkpoint retention and allowlisted approval audit export."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent.autonomy.models import AgentRun, RunStatus
from agent.autonomy.ownership import ExecutionBusy, ExecutionOwnership
from agent.autonomy.store import SCHEMA_VERSION, idempotency_digest

TERMINAL = (RunStatus.COMPLETED, RunStatus.FAILED)


def _connect(database: Path) -> sqlite3.Connection:
    path = database.resolve(strict=True)
    connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Open with the current HelixAgent store before maintenance")
        return connection
    except BaseException:
        connection.close()
        raise


def _record(run: AgentRun) -> dict:
    """No objectives, arguments, observations, errors, reasons or raw keys."""
    return {
        "schema": 1,
        "run_id": run.id,
        "owner": run.owner,
        "status": run.status.value,
        "updated_at": run.updated_at.isoformat(),
        "approvals": [
            {
                "task_id": approval.task_id,
                "tool": approval.tool,
                "risk": approval.risk.value,
                "approved": approval.approved,
                "actor": approval.decided_by,
                "decided_at": (
                    approval.decided_at.isoformat() if approval.decided_at else None
                ),
            }
            for approval in run.approvals
        ],
    }


def _decode(run_id: str, state: str) -> AgentRun:
    run = AgentRun.model_validate_json(state)
    if run.id != run_id:
        raise ValueError("Checkpoint identity mismatch")
    return run


def _write_export(path: Path, records) -> int:
    # Never overwrite an existing archive, and do not expose it via the API.
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    count = 0
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=True, allow_nan=False) + "\n")
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    return count


def _sync_archive_directory(path: Path) -> None:
    """Require durable parent-directory metadata before committing a purge."""
    if os.name != "posix":
        raise OSError("Retention apply requires POSIX directory fsync support")
    fd = os.open(path.resolve().parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def export_audit(database: Path, output: Path) -> int:
    """Export a consistent checkpoint snapshot as restricted JSON Lines."""
    with closing(_connect(database)) as connection, connection:
        connection.execute("BEGIN")
        rows = connection.execute("SELECT id, state_json FROM agent_runs ORDER BY id")
        return _write_export(
            output, (_record(_decode(run_id, state)) for run_id, state in rows),
        )


def retention_batch(
    database: Path, *, cutoff: datetime, limit: int = 100,
    apply: bool = False, audit_output: Path | None = None,
) -> dict:
    """Preview or purge old terminal records; never run as an online scheduler."""
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("Cutoff must be timezone-aware")
    cutoff = cutoff.astimezone(timezone.utc)
    if cutoff > datetime.now(timezone.utc) - timedelta(days=1):
        raise ValueError("Retain at least one day of history")
    if not 1 <= limit <= 500:
        raise ValueError("Batch limit must be between 1 and 500")
    if apply != (audit_output is not None):
        raise ValueError("Purge requires an audit output; preview does not write one")

    ownership = ExecutionOwnership(str(database.resolve(strict=True)))
    with closing(_connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        rows = connection.execute(
            "SELECT id, state_json FROM agent_runs "
            "WHERE julianday(updated_at) < julianday(?) "
            "AND json_extract(state_json, '$.status') IN ('completed', 'failed') "
            "AND NOT EXISTS (SELECT 1 FROM run_dispatch WHERE run_id=agent_runs.id) "
            "ORDER BY julianday(updated_at), id LIMIT ?",
            (cutoff.isoformat(), limit),
        ).fetchall()
        candidates = []
        for run_id, state in rows:
            run = _decode(run_id, state)
            if run.status not in TERMINAL or run.updated_at >= cutoff:
                raise ValueError("Checkpoint retention metadata mismatch")
            candidates.append(run)

        if not apply:
            return {"eligible": len(candidates), "purged": 0, "busy": 0}

        # Audit archive is written before database changes. If a later database
        # operation rolls back, the archive is evidence of candidates, not deletion.
        _write_export(audit_output, (_record(run) for run in candidates))
        _sync_archive_directory(audit_output)
        purged = 0
        busy = 0
        for run in candidates:
            try:
                with ownership.acquire(run.id):
                    keys = connection.execute(
                        "SELECT key FROM run_idempotency WHERE run_id=?", (run.id,),
                    ).fetchall()
                    connection.executemany(
                        "INSERT OR IGNORE INTO retired_idempotency(key_digest) VALUES (?)",
                        [(idempotency_digest(row[0]),) for row in keys],
                    )
                    connection.execute(
                        "DELETE FROM run_idempotency WHERE run_id=?", (run.id,),
                    )
                    connection.execute("DELETE FROM agent_runs WHERE id=?", (run.id,))
                    purged += 1
            except ExecutionBusy:
                busy += 1
        return {"eligible": len(candidates), "purged": purged, "busy": busy}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("export", "retention"))
    parser.add_argument("database", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.operation == "export":
        if args.output is None or args.apply:
            parser.error("Export requires --output and does not accept --apply")
        print(json.dumps({"exported": export_audit(args.database, args.output)}))
        return
    if not 1 <= args.days <= 36500:
        parser.error("--days must be between 1 and 36500")
    if args.apply != (args.output is not None):
        parser.error("Retention apply requires --output; preview does not accept it")
    result = retention_batch(
        args.database, cutoff=datetime.now(timezone.utc) - timedelta(days=args.days),
        limit=args.limit, apply=args.apply, audit_output=args.output,
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
