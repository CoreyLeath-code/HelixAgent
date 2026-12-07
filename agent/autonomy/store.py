"""Versioned SQLite checkpoints, durable dispatch and submission deduplication."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
from pathlib import Path

from agent.autonomy.models import AgentRun, RunStatus
from agent.autonomy.ownership import ExecutionOwnership

SCHEMA_VERSION = 2


class RunNotFoundError(KeyError):
    pass


class IdempotencyConflict(ValueError):
    pass


class BacklogFull(RuntimeError):
    pass


class IdempotencyRetired(ValueError):
    """A retained tombstone prevents a purged request from being replayed."""


def idempotency_digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class SQLiteRunStore:
    def __init__(
        self, path: str | Path | None = None, *, max_backlog: int | None = None,
    ) -> None:
        self.path = str(path or os.getenv("HELIXAGENT_RUN_DB", "data/helixagent_runs.db"))
        if self.path != ":memory:":
            self.path = str(Path(self.path).resolve())
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.max_backlog = (
            int(os.getenv("HELIXAGENT_MAX_BACKLOG", "128"))
            if max_backlog is None else max_backlog
        )
        if not 1 <= self.max_backlog <= 10000:
            raise ValueError("Invalid durable backlog capacity")
        self.ownership = ExecutionOwnership(self.path)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        try:
            self._connection.execute("PRAGMA busy_timeout = 5000")
            self._connection.execute("PRAGMA foreign_keys = ON")
            if self.path != ":memory:":
                self._connection.execute("PRAGMA journal_mode = WAL")
                self._connection.execute("PRAGMA synchronous = FULL")
            self._migrate()
        except BaseException:
            self._connection.close()
            raise

    def _migrate(self) -> None:
        with self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            version = self._connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, SCHEMA_VERSION):
                raise RuntimeError(f"Unsupported checkpoint database schema: {version}")
            if version == 0:
                # Version zero is the legacy unversioned agent_runs table.
                # Preserve JSON and do not enqueue historical runs implicitly.
                self._connection.execute(
                    "CREATE TABLE IF NOT EXISTS agent_runs "
                    "(id TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
                )
                self._connection.execute(
                    "CREATE TABLE run_dispatch "
                    "(run_id TEXT PRIMARY KEY REFERENCES agent_runs(id))"
                )
                self._connection.execute(
                    "CREATE TABLE run_idempotency "
                    "(key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, "
                    "run_id TEXT NOT NULL REFERENCES agent_runs(id))"
                )
                self._connection.execute("PRAGMA user_version = 1")
            if version in (0, 1):
                self._connection.execute(
                    "CREATE TABLE retired_idempotency "
                    "(key_digest TEXT PRIMARY KEY)"
                )
                self._connection.execute("PRAGMA user_version = 2")

    def check_readable(self) -> None:
        """Check table readability, not write capacity or disk availability."""
        with self._lock:
            self._connection.execute("SELECT id FROM agent_runs LIMIT 1").fetchone()
            self._connection.execute("SELECT run_id FROM run_dispatch LIMIT 1").fetchone()
            self._connection.execute(
                "SELECT key_digest FROM retired_idempotency LIMIT 1"
            ).fetchone()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> SQLiteRunStore:  # noqa: PYI034 - Python 3.10 compatibility
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _enqueue(self, run_id: str) -> None:
        # Called inside a writer transaction, so the count and insert are atomic.
        exists = self._connection.execute(
            "SELECT 1 FROM run_dispatch WHERE run_id = ?", (run_id,)
        ).fetchone()
        if exists:
            return
        count = self._connection.execute("SELECT COUNT(*) FROM run_dispatch").fetchone()[0]
        if count >= self.max_backlog:
            raise BacklogFull("Durable dispatch capacity exhausted")
        self._connection.execute(
            "INSERT OR IGNORE INTO run_dispatch(run_id) VALUES (?)", (run_id,)
        )

    def create(
        self, run: AgentRun, *, enqueue: bool = False,
        idempotency_key: str | None = None, fingerprint: str | None = None,
    ) -> tuple[AgentRun, bool]:
        """Atomically create checkpoint, optional dispatch and deduplication record."""
        if (idempotency_key is None) != (fingerprint is None):
            raise ValueError("Idempotency key and fingerprint must be supplied together")
        if run.status != RunStatus.PENDING:
            raise ValueError("New runs must be pending")
        with self._lock, self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            if idempotency_key is not None:
                retired = self._connection.execute(
                    "SELECT 1 FROM retired_idempotency WHERE key_digest = ?",
                    (idempotency_digest(idempotency_key),),
                ).fetchone()
                if retired:
                    raise IdempotencyRetired("Idempotency key retired; do not replay this request")
                row = self._connection.execute(
                    "SELECT fingerprint, run_id FROM run_idempotency WHERE key = ?",
                    (idempotency_key,),
                ).fetchone()
                if row is not None:
                    if row[0] != fingerprint:
                        raise IdempotencyConflict("Idempotency key reused with different request")
                    return self.get(row[1]), False
            run.touch()
            self._connection.execute(
                "INSERT INTO agent_runs(id, state_json, updated_at) VALUES (?, ?, ?)",
                (run.id, run.model_dump_json(), run.updated_at.isoformat()),
            )
            if enqueue:
                self._enqueue(run.id)
            if idempotency_key is not None:
                self._connection.execute(
                    "INSERT INTO run_idempotency(key, fingerprint, run_id) VALUES (?, ?, ?)",
                    (idempotency_key, fingerprint, run.id),
                )
            return run, True

    def save(self, run: AgentRun, *, enqueue: bool = False) -> None:
        if enqueue and run.status != RunStatus.PENDING:
            raise ValueError("Only pending runs may be enqueued")
        run.touch()
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO agent_runs(id, state_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET state_json=excluded.state_json, "
                "updated_at=excluded.updated_at",
                (run.id, run.model_dump_json(), run.updated_at.isoformat()),
            )
            if enqueue:
                self._enqueue(run.id)
            if run.status not in (RunStatus.PENDING, RunStatus.RUNNING):
                self._connection.execute("DELETE FROM run_dispatch WHERE run_id = ?", (run.id,))

    def queued_ids(self, limit: int = 16) -> list[str]:
        """Return a bounded FIFO snapshot; not a cross-process claim or lease."""
        if not 1 <= limit <= 100:
            raise ValueError("Invalid dispatch batch size")
        with self._lock:
            rows = self._connection.execute(
                "SELECT run_id FROM run_dispatch ORDER BY rowid LIMIT ?", (limit,)
            ).fetchall()
        return [row[0] for row in rows]

    def get(self, run_id: str) -> AgentRun:
        with self._lock:
            row = self._connection.execute(
                "SELECT state_json FROM agent_runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise RunNotFoundError(run_id)
        return AgentRun.model_validate_json(row[0])
