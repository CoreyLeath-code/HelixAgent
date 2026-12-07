"""Durable intent, interruption, and non-repeatable side-effect contracts."""

import threading
from pathlib import Path

import pytest

from agent.autonomy.models import RiskLevel, RunStatus, Task, TaskStatus
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import SQLiteRunStore
from agent.autonomy.tools import ToolRegistry, ToolSpec


class OneTaskPlanner:
    def create_plan(self, goal):
        return [Task(objective=goal.objective, tool="write")]

    def replan(self, run, _task):
        return run.plan


class SimulatedProcessLoss(BaseException):
    pass


def test_interruption_preserves_budget_and_does_not_repeat_write(tmp_path: Path):
    db = tmp_path / "runs.db"
    calls = []
    registry = ToolRegistry()

    def interrupted(_args):
        calls.append("effect")
        with SQLiteRunStore(db) as observer:
            saved = observer.get(run.id)
            assert saved.status == RunStatus.RUNNING
            assert saved.plan[0].status == TaskStatus.RUNNING
            assert saved.tool_calls == 1
            assert saved.iterations == 1
        raise SimulatedProcessLoss()

    registry.register(ToolSpec("write", interrupted, "Effect", risk=RiskLevel.WRITE))
    with SQLiteRunStore(db) as store:
        runtime = AutonomousRuntime(planner=OneTaskPlanner(), registry=registry, store=store)
        run = runtime.submit("Write once")
        paused = runtime.run(run.id)
        runtime.approve(run.id, paused.plan[0].id, True)
        with pytest.raises(SimulatedProcessLoss):
            runtime.run(run.id)

    with SQLiteRunStore(db) as reopened:
        recovered = AutonomousRuntime(
            planner=OneTaskPlanner(), registry=registry, store=reopened
        )
        failed = recovered.run(run.id)
        assert failed.status == RunStatus.FAILED
        assert failed.plan[0].status == TaskStatus.FAILED
        assert failed.tool_calls == 1
        assert "reconcile" in failed.error
        assert recovered.run(run.id).status == RunStatus.FAILED
    assert calls == ["effect"]


def test_side_effect_failure_is_not_retried(tmp_path: Path):
    calls = []
    registry = ToolRegistry()

    def uncertain(_args):
        calls.append("effect")
        raise RuntimeError("response lost")

    registry.register(ToolSpec("write", uncertain, "Effect", risk=RiskLevel.WRITE))
    with SQLiteRunStore(tmp_path / "runs.db") as store:
        runtime = AutonomousRuntime(planner=OneTaskPlanner(), registry=registry, store=store)
        run = runtime.submit("Write once")
        paused = runtime.run(run.id)
        runtime.approve(run.id, paused.plan[0].id, True)
        failed = runtime.run(run.id)
        assert failed.status == RunStatus.FAILED
        assert failed.tool_calls == 1
    assert calls == ["effect"]


def test_side_effect_timeout_is_not_retried(tmp_path: Path):
    entered = threading.Event()
    release = threading.Event()
    registry = ToolRegistry()

    def delayed(_args):
        entered.set()
        release.wait(2)
        return "possibly applied"

    registry.register(
        ToolSpec("write", delayed, "Effect", risk=RiskLevel.WRITE, timeout_seconds=0.01)
    )
    try:
        with SQLiteRunStore(tmp_path / "runs.db") as store:
            runtime = AutonomousRuntime(planner=OneTaskPlanner(), registry=registry, store=store)
            run = runtime.submit("Write once")
            paused = runtime.run(run.id)
            runtime.approve(run.id, paused.plan[0].id, True)
            failed = runtime.run(run.id)
            assert entered.wait(1)
            assert failed.status == RunStatus.FAILED
            assert failed.tool_calls == 1
            assert "timed out" in failed.error
    finally:
        release.set()


def test_pending_approval_is_not_replayed_and_lock_pool_is_bounded(tmp_path: Path):
    registry = ToolRegistry()
    registry.register(ToolSpec("write", lambda _: "ok", "Effect", risk=RiskLevel.WRITE))
    with SQLiteRunStore(tmp_path / "runs.db") as store:
        runtime = AutonomousRuntime(planner=OneTaskPlanner(), registry=registry, store=store)
        run = runtime.submit("Write once")
        first = runtime.run(run.id)
        second = runtime.run(run.id)
        assert second == first
        assert second.tool_calls == 0
        assert len(second.approvals) == 1
        assert len({runtime._lock_for_run(str(i)) for i in range(2000)}) <= 64
