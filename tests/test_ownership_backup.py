"""Local process ownership, real crash boundary and conservative restore."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from agent.autonomy.backup import copy_checkpoint
from agent.autonomy.models import RiskLevel, RunStatus, Task
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import BacklogFull, SQLiteRunStore
from agent.autonomy.tools import ToolRegistry, ToolSpec
from api.main import app
import api.main as service


def test_backlog_and_duplicate_are_atomic(tmp_path: Path):
    with SQLiteRunStore(tmp_path / "queue.db", max_backlog=1) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            run = runtime.submit("summarize", enqueue=True, idempotency_key="one")
            with pytest.raises(BacklogFull):
                runtime.submit("other", enqueue=True, idempotency_key="two")
            assert runtime.submit("summarize", enqueue=True, idempotency_key="one").id == run.id
            assert store.queued_ids() == [run.id]
            runtime.run(run.id)
            assert store.queued_ids() == []
            other = runtime.submit("other", enqueue=True, idempotency_key="two")
            assert other.id != run.id
        finally:
            runtime.registry.close()


@pytest.mark.asyncio
async def test_api_full_backlog_returns_503(tmp_path: Path, monkeypatch):
    with SQLiteRunStore(tmp_path / "api.db", max_backlog=1) as store:
        runtime = AutonomousRuntime(store=store)
        monkeypatch.setattr(service, "runtime", runtime)
        try:
            run = runtime.submit("summarize", enqueue=True)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post("/runs", json={"objective": "other"})
                assert response.status_code == 503
                assert response.headers["retry-after"] == "1"
            assert store.queued_ids() == [run.id]
        finally:
            runtime.registry.close()


def test_backup_restore_quarantines_nonterminal_and_preserves_dedup(tmp_path: Path):
    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    with SQLiteRunStore(source) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            completed = runtime.submit("summarize")
            runtime.run(completed.id)
            pending = runtime.submit("other", enqueue=True, idempotency_key="old")
            copy_checkpoint(source, backup)
            assert store.get(pending.id).status == RunStatus.PENDING
        finally:
            runtime.registry.close()
    copy_checkpoint(backup, restored, restore=True)
    with pytest.raises(FileExistsError):
        copy_checkpoint(backup, restored, restore=True)
    with SQLiteRunStore(restored) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            assert store.get(completed.id).status == RunStatus.COMPLETED
            assert store.get(pending.id).status == RunStatus.FAILED
            assert store.queued_ids() == []
            assert runtime.submit("other", enqueue=True, idempotency_key="old").id == pending.id
        finally:
            runtime.registry.close()


def test_live_owner_and_crash_after_external_effect(tmp_path: Path):
    db = tmp_path / "crash.db"
    effect = tmp_path / "effect.txt"
    # The child writes and fsyncs an external marker, waits for parent verification,
    # then exits without checkpointing tool completion or running cleanup.
    code = """
import os
import sys
from agent.autonomy.models import RiskLevel, Task
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import SQLiteRunStore
from agent.autonomy.tools import ToolRegistry, ToolSpec

class Planner:
    def create_plan(self, goal):
        return [Task(objective=goal.objective, tool="effect")]
    def replan(self, run, task):
        return run.plan

def handler(args):
    with open(sys.argv[2], "a", encoding="utf-8") as handle:
        handle.write("effect\\n")
        handle.flush()
        os.fsync(handle.fileno())
    print("effect-written", flush=True)
    sys.stdin.readline()
    os._exit(23)

registry = ToolRegistry()
registry.register(ToolSpec("effect", handler, "Effect", risk=RiskLevel.WRITE, timeout_seconds=30))
runtime = AutonomousRuntime(planner=Planner(), registry=registry, store=SQLiteRunStore(sys.argv[1]))
run = runtime.submit("write", enqueue=True)
paused = runtime.run(run.id)
runtime.approve(run.id, paused.plan[0].id, True, enqueue=True)
print(run.id, flush=True)
runtime.run(run.id)
"""
    # A separate reader thread makes the child's stdout deadline bounded.
    import queue
    import threading

    messages = queue.Queue()
    with subprocess.Popen(
        [sys.executable, "-c", code, str(db), str(effect)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    ) as process:
        def read_lines():
            for line in process.stdout:
                messages.put(line.strip())

        threading.Thread(target=read_lines, daemon=True).start()
        try:
            run_id = messages.get(timeout=30)
            assert messages.get(timeout=10) == "effect-written"
            with SQLiteRunStore(db) as store:
                registry = ToolRegistry()
                registry.register(ToolSpec("effect", lambda _: pytest.fail("replayed"),
                                           "Effect", risk=RiskLevel.WRITE))
                runtime = AutonomousRuntime(registry=registry, store=store)
                try:
                    assert runtime.run(run_id).status == RunStatus.RUNNING
                    assert store.get(run_id).tool_calls == 1
                    process.stdin.write("\n")
                    process.stdin.flush()
                    assert process.wait(timeout=10) == 23
                    failed = runtime.run(run_id)
                    assert failed.status == RunStatus.FAILED
                    assert failed.tool_calls == 1
                    assert "reconcile" in failed.error
                    assert store.queued_ids() == []
                    assert effect.read_text(encoding="utf-8") == "effect\n"
                finally:
                    registry.close()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
