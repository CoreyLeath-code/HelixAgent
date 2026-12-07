"""Protected-mode role boundaries and readiness contracts."""

import hashlib
import sqlite3

import pytest
from httpx import ASGITransport, AsyncClient

from api.main import app, runtime


@pytest.fixture
def protected(monkeypatch):
    # Derive ephemeral test credentials; never embed a real secret.
    import secrets

    client = secrets.token_urlsafe(32)
    operator = secrets.token_urlsafe(32)
    monkeypatch.setenv("HELIXAGENT_API_MODE", "protected")
    monkeypatch.setenv(
        "HELIXAGENT_CLIENT_KEY_SHA256", hashlib.sha256(client.encode()).hexdigest()
    )
    monkeypatch.setenv(
        "HELIXAGENT_OPERATOR_KEY_SHA256", hashlib.sha256(operator.encode()).hexdigest()
    )
    return {"Authorization": f"Bearer {client}"}, {"Authorization": f"Bearer {operator}"}


@pytest.mark.asyncio
async def test_protected_endpoints(protected):
    client_auth, operator_auth = protected
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/ready")).status_code == 200
        assert (await client.get("/metrics")).status_code == 401
        assert (await client.get("/runs/missing")).status_code == 401
        assert (await client.get("/runs/missing", headers=client_auth)).status_code == 404
        assert (await client.get("/metrics", headers=operator_auth)).status_code == 200
        denied = await client.post("/runs", json={"objective": "Summarize"})
        assert denied.status_code == 401
        created = await client.post(
            "/runs", json={"objective": "Summarize"}, headers=client_auth
        )
        assert created.status_code == 202
        run_id = created.json()["id"]
        resume = f"/runs/{run_id}/resume"
        approval = f"/runs/{run_id}/approvals/missing"
        assert (await client.post(resume, headers=client_auth)).status_code == 403
        rejected = await client.post(approval, json={"approved": True}, headers=client_auth)
        assert rejected.status_code == 403
        assert (await client.post(resume, headers=operator_auth)).json()["status"] == "completed"


@pytest.mark.asyncio
async def test_misconfigured_protected_mode_fails_closed(monkeypatch):
    monkeypatch.setenv("HELIXAGENT_API_MODE", "protected")
    monkeypatch.delenv("HELIXAGENT_CLIENT_KEY_SHA256", raising=False)
    monkeypatch.delenv("HELIXAGENT_OPERATOR_KEY_SHA256", raising=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/runs/missing")
        assert response.status_code == 503


@pytest.mark.asyncio
async def test_readiness_separates_store_failure_from_liveness(monkeypatch):
    def unavailable():
        raise sqlite3.OperationalError("private database detail")

    monkeypatch.setattr(runtime.store, "check_readable", unavailable)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/ready")
        assert response.status_code == 503
        assert response.json() == {"detail": "Checkpoint store unavailable"}
        assert (await client.get("/health")).status_code == 200
