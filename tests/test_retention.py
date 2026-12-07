"""Retention never replays retired keys or deletes active checkpoint state."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from agent.autonomy.backup import copy_checkpoint
from agent.autonomy.models import ApprovalRequest, RiskLevel, RunStatus
from agent.autonomy.retention import export_audit, retention_batch
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import IdempotencyRetired, RunNotFoundError, SQLiteRunStore
from api.main import app
import api.main as service


def age_run(path, run):
    run.updated_at = datetime.now(timezone.utc) - timedelta(days=60)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE agent_runs SET state_json=?, updated_at=? WHERE id=?",
            (run.model_dump_json(), run.updated_at.isoformat(), run.id),
        )


def cutoff():
    return datetime.now(timezone.utc) - timedelta(days=30)


def test_preview_purge_export_and_tombstone(tmp_path: Path):
    path = tmp_path / "runs.db"
    archive = tmp_path / "purge.jsonl"
    with SQLiteRunStore(path) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            old = runtime.submit("private objective", enqueue=True, idempotency_key="old-key")
            old = runtime.run(old.id)
            old.approvals.append(ApprovalRequest(
                task_id="task", tool="write", risk=RiskLevel.WRITE,
                reason="private reason", approved=True, decided_by="named:operator",
                decided_at=datetime.now(timezone.utc),
            ))
            age_run(path, old)
            waiting = runtime.submit("waiting")
            waiting.status = RunStatus.WAITING_APPROVAL
            store.save(waiting)
            age_run(path, waiting)
            pending = runtime.submit("pending", enqueue=True)
            age_run(path, pending)
            fresh = runtime.run(runtime.submit("fresh").id)
            assert retention_batch(path, cutoff=cutoff()) == {
                "eligible": 1, "purged": 0, "busy": 0,
            }
            assert store.get(old.id).status == RunStatus.COMPLETED
            assert not archive.exists()
            result = retention_batch(path, cutoff=cutoff(), apply=True, audit_output=archive)
            assert result == {"eligible": 1, "purged": 1, "busy": 0}
            with pytest.raises(RunNotFoundError):
                store.get(old.id)
            with pytest.raises(IdempotencyRetired):
                runtime.submit("private objective", idempotency_key="old-key", enqueue=True)
            with pytest.raises(IdempotencyRetired):
                runtime.submit("different", idempotency_key="old-key")
            assert store.get(waiting.id).status == RunStatus.WAITING_APPROVAL
            assert store.get(pending.id).status == RunStatus.PENDING
            assert store.get(fresh.id).status == RunStatus.COMPLETED
            assert store.queued_ids() == [pending.id]
            text = archive.read_text(encoding="utf-8")
            assert "private objective" not in text
            assert "private reason" not in text
            assert "old-key" not in text
            record = json.loads(text)
            assert record["run_id"] == old.id
            assert record["approvals"][0]["actor"] == "named:operator"
            assert record["approvals"][0]["approved"] is True
            export = tmp_path / "all.jsonl"
            assert export_audit(path, export) == 3
            assert len(export.read_text(encoding="utf-8").splitlines()) == 3
            snapshot = tmp_path / "snapshot.db"
            restored = tmp_path / "restored.db"
            copy_checkpoint(path, snapshot)
            copy_checkpoint(snapshot, restored, restore=True)
            with SQLiteRunStore(restored) as recovered:
                retry = AutonomousRuntime(store=recovered)
                try:
                    with pytest.raises(IdempotencyRetired):
                        retry.submit("private objective", idempotency_key="old-key")
                finally:
                    retry.registry.close()
        finally:
            runtime.registry.close()


def test_archive_failure_does_not_delete_and_live_owner_is_skipped(tmp_path: Path):
    path = tmp_path / "runs.db"
    archive = tmp_path / "existing.jsonl"
    with SQLiteRunStore(path) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            run = runtime.run(runtime.submit("old").id)
            age_run(path, run)
            archive.write_text("existing", encoding="utf-8")
            with pytest.raises(FileExistsError):
                retention_batch(path, cutoff=cutoff(), apply=True, audit_output=archive)
            assert store.get(run.id).status == RunStatus.COMPLETED
            assert archive.read_text(encoding="utf-8") == "existing"
            with store.ownership.acquire(run.id):
                result = retention_batch(
                    path, cutoff=cutoff(), apply=True, audit_output=tmp_path / "busy.jsonl",
                )
                assert result == {"eligible": 1, "purged": 0, "busy": 1}
            assert store.get(run.id).status == RunStatus.COMPLETED
        finally:
            runtime.registry.close()


def test_v1_migration_preserves_idempotency(tmp_path: Path):
    path = tmp_path / "legacy.db"
    with SQLiteRunStore(path) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            run = runtime.submit("legacy", idempotency_key="existing", enqueue=True)
        finally:
            runtime.registry.close()
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE retired_idempotency")
        connection.execute("PRAGMA user_version=1")
    with SQLiteRunStore(path) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            assert runtime.submit("legacy", idempotency_key="existing").id == run.id
            assert store.queued_ids() == [run.id]
        finally:
            runtime.registry.close()


@pytest.mark.asyncio
async def test_retired_key_api_returns_410(tmp_path: Path, monkeypatch):
    path = tmp_path / "api.db"
    with SQLiteRunStore(path) as store:
        runtime = AutonomousRuntime(store=store)
        monkeypatch.setattr(service, "runtime", runtime)
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                headers = {"Idempotency-Key": "old"}
                first = await client.post("/runs", json={"objective": "summarize"}, headers=headers)
                assert first.status_code == 202
                run = store.get(first.json()["id"])
                age_run(path, run)
                retention_batch(
                    path, cutoff=cutoff(), apply=True, audit_output=tmp_path / "retired.jsonl",
                )
                retry = await client.post("/runs", json={"objective": "summarize"}, headers=headers)
                assert retry.status_code == 410
                assert store.queued_ids() == []
        finally:
            runtime.registry.close()


def test_directory_sync_failure_prevents_purge(tmp_path: Path, monkeypatch):
    from agent.autonomy import retention

    path = tmp_path / "sync.db"
    with SQLiteRunStore(path) as store:
        runtime = AutonomousRuntime(store=store)
        try:
            run = runtime.run(runtime.submit("old", idempotency_key="retry").id)
            age_run(path, run)

            def fail(_path):
                raise OSError("directory sync unavailable")

            monkeypatch.setattr(retention, "_sync_archive_directory", fail)
            with pytest.raises(OSError, match="directory sync unavailable"):
                retention_batch(
                    path, cutoff=cutoff(), apply=True,
                    audit_output=tmp_path / "archive.jsonl",
                )
            assert store.get(run.id).status == RunStatus.COMPLETED
            assert runtime.submit("old", idempotency_key="retry").id == run.id
        finally:
            runtime.registry.close()
