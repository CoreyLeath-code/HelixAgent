"""Regression contracts for execution capacity and untrusted input bounds."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from httpx import ASGITransport, AsyncClient

from agent.autonomy.models import Task
from agent.autonomy.tools import ToolRegistry, ToolSpec
from api.admission import Admission
from api.main import app
import api.main as service


def test_timeout_retains_capacity_until_handler_finishes():
    entered = threading.Event()
    release = threading.Event()

    def slow(_args):
        entered.set()
        release.wait(5)
        return "finished"

    registry = ToolRegistry(max_workers=1)
    registry.register(ToolSpec("slow", slow, "Slow", timeout_seconds=0.05))
    registry.register(ToolSpec("fast", lambda _: "ok", "Fast"))
    try:
        failed = registry.execute(Task(objective="slow", tool="slow"))
        assert entered.is_set()
        assert "timed out" in failed.error
        for _ in range(20):
            rejected = registry.execute(Task(objective="fast", tool="fast"))
            assert "capacity exhausted" in rejected.error
        release.set()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            result = registry.execute(Task(objective="fast", tool="fast"))
            if result.success:
                assert result.output == "ok"
                break
            time.sleep(0.01)
        else:
            pytest.fail("Slot was not released after handler completion")
    finally:
        release.set()
        registry.close()


@pytest.mark.parametrize(
    ("output", "error"),
    [
        ("x" * 2048, "byte limit"),
        ({"bad": float("nan")}, "finite JSON"),
        (object(), "finite JSON"),
    ],
)
def test_output_must_be_bounded_finite_json(output, error):
    registry = ToolRegistry(max_workers=1, max_output_bytes=1024)
    try:
        registry.register(ToolSpec("output", lambda _: output, "Output"))
        result = registry.execute(Task(objective="output", tool="output"))
        assert not result.success
        assert error in result.error
    finally:
        registry.close()


def test_parallel_tools_respect_worker_limit():
    barrier = threading.Barrier(3)
    release = threading.Event()
    registry = ToolRegistry(max_workers=2)

    def handler(_args):
        barrier.wait(timeout=5)
        release.wait(5)
        return "ok"

    registry.register(ToolSpec("hold", handler, "Hold"))
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(registry.execute, Task(objective="hold", tool="hold"))
                    for _ in range(2)]
            try:
                barrier.wait(timeout=5)
                rejected = registry.execute(Task(objective="hold", tool="hold"))
                assert "capacity exhausted" in rejected.error
            finally:
                release.set()
            assert all(job.result().success for job in jobs)
    finally:
        registry.close()


@pytest.mark.asyncio
async def test_overload_rejects_before_creating_run(monkeypatch):
    limited = Admission(1)
    monkeypatch.setattr(service, "admission", limited)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        with limited.reserve():
            response = await client.post("/runs", json={"objective": "Summarize"})
            assert response.status_code == 503
            assert response.headers["retry-after"] == "1"
            assert (await client.get("/health")).status_code == 200
        for _ in range(2):
            response = await client.post("/runs", json={"objective": "Summarize"})
            assert response.status_code == 202
            run_id = response.json()["id"]
            assert (await client.get(f"/runs/{run_id}")).json()["status"] == "completed"


@pytest.mark.asyncio
async def test_rejects_large_declared_and_chunked_requests():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/runs", content=b"x" * 32769)
        assert response.status_code == 413

        async def chunks():
            yield b"x" * 20000
            yield b"x" * 20000

        response = await client.post("/runs", content=chunks())
        assert response.status_code == 413
        assert (await client.post("/runs", json={"objective": "Summarize"})).status_code == 202
