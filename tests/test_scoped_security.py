"""Named-principal isolation, approval attribution and prediction contention."""

import hashlib
import json
import secrets
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from agent.autonomy.models import RiskLevel, RunStatus, Task
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import SQLiteRunStore
from agent.autonomy.tools import ToolRegistry, ToolSpec
from api.main import app
import api.main as service


@pytest.fixture
def identities(monkeypatch):
    headers = {}
    rows = []
    for name, role in (("alice", "client"), ("bob", "client"), ("ops", "operator")):
        token = secrets.token_urlsafe(32)
        headers[name] = {"Authorization": f"Bearer {token}"}
        rows.append({
            "subject": name, "role": role,
            "sha256": hashlib.sha256(token.encode()).hexdigest(),
        })
    monkeypatch.setenv("HELIXAGENT_API_MODE", "scoped")
    monkeypatch.setenv("HELIXAGENT_PRINCIPALS_JSON", json.dumps(rows))
    return headers


@pytest.mark.asyncio
async def test_owner_and_idempotency_isolation(tmp_path: Path, monkeypatch, identities):
    with SQLiteRunStore(tmp_path / "scoped.db") as store:
        runtime = AutonomousRuntime(store=store)
        monkeypatch.setattr(service, "runtime", runtime)
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                async def submit(name):
                    headers = dict(identities[name], **{"Idempotency-Key": "shared"})
                    response = await client.post(
                        "/runs", json={"objective": "summarize"}, headers=headers,
                    )
                    assert response.status_code == 202
                    return response.json()["id"]

                alice = await submit("alice")
                bob = await submit("bob")
                assert alice != bob
                assert await submit("alice") == alice
                assert store.get(alice).owner == "alice"
                assert store.get(bob).owner == "bob"
                route = f"/runs/{alice}"
                assert (await client.get(route, headers=identities["bob"])).status_code == 404
                assert (await client.get(route, headers=identities["alice"])).status_code == 200
                assert (await client.get(route, headers=identities["ops"])).status_code == 200
                assert (await client.post(route + "/resume",
                                          headers=identities["bob"])).status_code == 403
                assert (await client.get("/metrics", headers=identities["alice"])).status_code == 403
                assert (await client.get("/metrics", headers=identities["ops"])).status_code == 200
                monkeypatch.setenv("HELIXAGENT_API_MODE", "local")
                assert (await client.get(route)).status_code == 404
                assert (await client.post(route + "/resume")).status_code == 404
        finally:
            runtime.registry.close()


@pytest.mark.asyncio
async def test_named_operator_decision_is_persisted(tmp_path: Path, monkeypatch, identities):
    class Planner:
        def create_plan(self, goal):
            return [Task(objective=goal.objective, tool="write")]

        def replan(self, run, _task):
            return run.plan

    registry = ToolRegistry()
    registry.register(ToolSpec("write", lambda _: "done", "Write", risk=RiskLevel.WRITE))
    with SQLiteRunStore(tmp_path / "audit.db") as store:
        runtime = AutonomousRuntime(store=store, planner=Planner(), registry=registry)
        monkeypatch.setattr(service, "runtime", runtime)
        try:
            run = runtime.submit("write", owner="alice")
            paused = runtime.run(run.id)
            route = f"/runs/{run.id}/approvals/{paused.plan[0].id}"
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                denied = await client.post(route, json={"approved": True},
                                           headers=identities["alice"])
                assert denied.status_code == 403
                approved = await client.post(route, json={"approved": True},
                                             headers=identities["ops"])
                assert approved.status_code == 200
            saved = store.get(run.id)
            assert saved.status == RunStatus.COMPLETED
            assert saved.approvals[0].decided_by == "named:ops"
            assert saved.approvals[0].decided_at is not None
            assert saved.approvals[0].approved is True
        finally:
            registry.close()


@pytest.mark.asyncio
async def test_invalid_named_configuration_fails_closed(monkeypatch, identities):
    rows = json.loads(service.os.environ["HELIXAGENT_PRINCIPALS_JSON"])
    rows[1]["sha256"] = rows[0]["sha256"]
    monkeypatch.setenv("HELIXAGENT_PRINCIPALS_JSON", json.dumps(rows))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/runs", json={"objective": "summarize"},
                                     headers=identities["alice"])
        assert response.status_code == 503


@pytest.mark.asyncio
async def test_predict_contention_is_retryable_and_durable(tmp_path: Path, monkeypatch):
    with SQLiteRunStore(tmp_path / "predict.db") as store:
        runtime = AutonomousRuntime(store=store)
        monkeypatch.setattr(service, "runtime", runtime)
        monkeypatch.setattr(runtime, "run", store.get)
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post("/predict", json={"prompt": "summarize"})
                assert response.status_code == 503
                assert response.headers["retry-after"] == "1"
                run_id = response.json()["detail"]["run_id"]
                assert store.queued_ids() == [run_id]
                assert store.get(run_id).status == RunStatus.PENDING
        finally:
            runtime.registry.close()
