"""Durable SQLite run store used for checkpointing and process recovery."""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

from agent.autonomy.models import AgentRun


class RunNotFoundError(KeyError):
    pass


class SQLiteRunStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = str(path or os.getenv("HELIXAGENT_RUN_DB", "data/helixagent_runs.db"))
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.execute("PRAGMA busy_timeout = 5000")
        if self.path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.execute("PRAGMA synchronous = FULL")
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS agent_runs "
            "(id TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        self._connection.commit()

    def check_readable(self) -> None:
        """Check that the checkpoint table is reachable; not a write or disk-capacity probe."""
        with self._lock:
            self._connection.execute("SELECT id FROM agent_runs LIMIT 1").fetchone()

    def close(self) -> None:
        """Release the database handle deterministically."""
        with self._lock:
            self._connection.close()

    def __enter__(self) -> SQLiteRunStore:  # noqa: PYI034 - Python 3.10 compatibility
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def save(self, run: AgentRun) -> None:
        run.touch()
        with self._lock:
            self._connection.execute(
                "INSERT INTO agent_runs(id, state_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET state_json=excluded.state_json, "
                "updated_at=excluded.updated_at",
                (run.id, run.model_dump_json(), run.updated_at.isoformat()),
            )
            self._connection.commit()

    def get(self, run_id: str) -> AgentRun:
        with self._lock:
            row = self._connection.execute(
                "SELECT state_json FROM agent_runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise RunNotFoundError(run_id)
        return AgentRun.model_validate_json(row[0])
