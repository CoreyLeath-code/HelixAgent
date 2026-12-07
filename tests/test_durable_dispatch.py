"""SQLite migration, durable dispatch, and idempotency contracts."""

import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from agent.autonomy.models import AgentRun, GoalSpec, RunStatus
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import IdempotencyConflict, SQLiteRunStore
from api.admission import Admission
from api.dispatch import DispatchWorker
from api.main import app
import api.main as service


def test_migrates_legacy_without_implicitly_scheduling(tmp_path: Path):
    path = tmp_path / "legacy.db"
    run = AgentRun(goal=GoalSpec(objective="legacy"))
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE agent_runs (id TEXT PRIMARY KEY, state_json TEXT NOT NULL, "
            "updated_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO agent_runs VALUES (?, ?, ?)",
            (run.id, run.model_dump_json(), run.updated_at.isoformat()),
        )
    with SQLiteRunStore(path) as store:
        assert store.get(run.id) == run
        assert store.queued_ids() == []
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        connection.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="Unsupported checkpoint database schema"):
        SQLiteRunStore(path)


def test_concurrent_idempotency_across_database_connections(tmp_path: Path):
    path = tmp_path / "shared.db"
    with SQLiteRunStore(path) as first, SQLiteRunStore(path) as second:
        runtimes = [AutonomousRuntime(store=first), AutonomousRuntime(store=second)]
        try:
            def submit(runtime):
                return runtime.submit("summarize", enqueue=True, idempotency_key="retry-1")

            with ThreadPoolExecutor(max_workers=2) as pool:
                runs = list(pool.map(submit, runtimes))
            assert runs[0].id == runs[1].id
            assert first.queued_ids() == [runs[0].id]
            with pytest.raises(IdempotencyConflict):
                runtimes[0].submit("different", enqueue=True, idempotency_key="retry-1")
            assert first.queued_ids() == [runs[0].id]
        finally:
            for runtime in runtimes:
                runtime.registry.close()


@pytest.mark.parametrize("interrupted", [False, True])
def test_dispatch_recovers_after_process_exit(tmp_path: Path, interrupted: bool):
    path = tmp_path / "restart.db"
    # Exit without shutdown after persisting acceptance or a running checkpoint.
    code = """
import os
import sys
from agent.autonomy.models import RunStatus
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import SQLiteRunStore

runtime = AutonomousRuntime(store=SQLiteRunStore(sys.argv[1]))
run = runtime.submit("summarize", enqueue=True)
if sys.argv[2] == "True":
    run.status = RunStatus.RUNNING
    runtime.store.save(run)
print(run.id, flush=True)
os._exit(0)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(path), str(interrupted)],
        capture_output=True, text=True, check=True, timeout=30,
    )
    run_id = result.stdout.strip().splitlines()[-1]
    with SQLiteRunStore(path) as store:
        assert store.queued_ids() == [run_id]
        runtime = AutonomousRuntime(store=store)
        worker = DispatchWorker(runtime, Admission(1))
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and store.queued_ids():
                time.sleep(0.02)
            assert store.queued_ids() == []
            run = store.get(run_id)
            if interrupted:
                assert run.status == RunStatus.FAILED
                assert run.tool_calls == 0
                assert "reconcile" in run.error
            else:
                assert run.status == RunStatus.COMPLETED
                assert run.tool_calls == 1
        finally:
            worker.stop()
            runtime.registry.close()


@pytest.mark.asyncio
async def test_api_idempotent_replay_and_conflict(tmp_path: Path, monkeypatch):
    with SQLiteRunStore(tmp_path / "api.db") as store:
        runtime = AutonomousRuntime(store=store)
        monkeypatch.setattr(service, "runtime", runtime)
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                headers = {"Idempotency-Key": "retry-1"}
                first = await client.post("/runs", json={"objective": "summarize"}, headers=headers)
                second = await client.post("/runs", json={"objective": "summarize"}, headers=headers)
                assert first.status_code == second.status_code == 202
                assert first.json()["id"] == second.json()["id"]
                assert store.get(first.json()["id"]).tool_calls == 1
                conflict = await client.post("/runs", json={"objective": "other"}, headers=headers)
                assert conflict.status_code == 409
                assert store.queued_ids() == []
        finally:
            runtime.registry.close()
