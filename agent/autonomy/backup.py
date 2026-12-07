"""Consistent SQLite backup and conservative offline restoration.

Usage: python -m agent.autonomy.backup {backup,restore} SOURCE DESTINATION
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from agent.autonomy.models import AgentRun, RunStatus, TaskStatus
from agent.autonomy.store import SCHEMA_VERSION


def _validate(connection: sqlite3.Connection) -> None:
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version not in (1, SCHEMA_VERSION):
        raise ValueError("Unsupported backup schema")
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Database integrity check failed")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Database foreign key check failed")
    # Check required tables even if an otherwise valid SQLite database is empty.
    tables = ["agent_runs", "run_dispatch", "run_idempotency"]
    if version == SCHEMA_VERSION:
        tables.append("retired_idempotency")
    for table in tables:
        if connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone() is None:
            raise ValueError("Missing checkpoint table")


def copy_checkpoint(source: Path, destination: Path, *, restore: bool = False) -> None:
    """Copy to a NEW file; restored nonterminal work is quarantined, never replayed."""
    source = source.resolve(strict=True)
    destination = destination.resolve()
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
    os.close(fd)
    try:
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original,
            closing(sqlite3.connect(destination)) as target,
        ):
            original.backup(target)
            _validate(target)
            if restore:
                with target:
                    rows = target.execute("SELECT id, state_json FROM agent_runs").fetchall()
                    for run_id, state in rows:
                        run = AgentRun.model_validate_json(state)
                        if run.id != run_id:
                            raise ValueError("Checkpoint identity mismatch")
                        if run.status in (RunStatus.COMPLETED, RunStatus.FAILED):
                            continue
                        for task in run.plan:
                            if task.status == TaskStatus.RUNNING:
                                task.status = TaskStatus.FAILED
                        run.status = RunStatus.FAILED
                        run.error = "Restored nonterminal checkpoint; reconcile external effects"
                        run.touch()
                        target.execute(
                            "UPDATE agent_runs SET state_json=?, updated_at=? WHERE id=?",
                            (run.model_dump_json(), run.updated_at.isoformat(), run_id),
                        )
                    target.execute("DELETE FROM run_dispatch")
            _validate(target)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("backup", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    copy_checkpoint(args.source, args.destination, restore=args.operation == "restore")
    print("Checkpoint copy validated")


if __name__ == "__main__":
    main()
