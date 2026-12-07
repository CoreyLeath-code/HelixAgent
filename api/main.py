# api/main.py

"""
HelixAgent FastAPI Application
-------------------------------
Main API entrypoint. Mounts monitoring (Prometheus + OpenTelemetry) and
exposes core routes for agent inference.
"""

import os
import sqlite3

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agent.autonomy.models import AgentRun
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import RunNotFoundError
from agent.version import get_version
from api.monitoring import setup_monitoring
from api.security import require_operator, require_run_access

APP_VERSION = get_version()

app = FastAPI(
    title="HelixAgent API",
    description="Modular AI agent framework for automation, reasoning, and decision-making.",
    version=APP_VERSION,
)

# Attach Prometheus metrics + OpenTelemetry tracing
setup_monitoring(app)


class PredictRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4_000)


class RunRequest(BaseModel):
    objective: str = Field(min_length=1, max_length=4_000)
    max_iterations: int = Field(default=12, ge=1, le=100)
    tool_budget: int = Field(default=10, ge=1, le=100)


class ApprovalDecision(BaseModel):
    approved: bool


runtime = AutonomousRuntime()


@app.get("/", include_in_schema=False)
async def root():
    """Redirect root to health check."""
    return JSONResponse({"status": "ok", "service": "HelixAgent"})


@app.get("/health", tags=["Operations"])
async def health():
    """Liveness / readiness probe for container orchestration."""
    return {"status": "healthy", "version": APP_VERSION}


@app.get("/ready", tags=["Operations"])
def readiness():
    """Report checkpoint readability separately from liveness."""
    try:
        runtime.store.check_readable()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="Checkpoint store unavailable") from exc
    return {"status": "ready", "version": APP_VERSION}


@app.post("/predict", tags=["Agent"], dependencies=[Depends(require_run_access)])
def predict(payload: PredictRequest):
    """Backward-compatible synchronous endpoint."""
    run = runtime.submit(payload.prompt)
    completed = runtime.run(run.id)
    if completed.error:
        raise HTTPException(status_code=503, detail={"run_id": run.id, "error": completed.error})
    return {"run_id": run.id, "status": completed.status, "result": completed.final_output}


@app.post(
    "/runs", response_model=AgentRun, status_code=status.HTTP_202_ACCEPTED,
    tags=["Agent"], dependencies=[Depends(require_run_access)],
)
def create_run(payload: RunRequest, background_tasks: BackgroundTasks) -> AgentRun:
    """Create a durable autonomous run and execute it outside the request lifecycle."""
    run = runtime.submit(
        payload.objective,
        max_iterations=payload.max_iterations,
        tool_budget=payload.tool_budget,
    )
    background_tasks.add_task(runtime.run, run.id)
    return run


@app.get(
    "/runs/{run_id}", response_model=AgentRun, tags=["Agent"],
    dependencies=[Depends(require_run_access)],
)
def get_run(run_id: str) -> AgentRun:
    try:
        return runtime.store.get(run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.post(
    "/runs/{run_id}/resume", response_model=AgentRun, tags=["Agent"],
    dependencies=[Depends(require_operator)],
)
def resume_run(run_id: str) -> AgentRun:
    """Execute a pending run or reconcile an interrupted checkpoint without replay."""
    try:
        return runtime.run(run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.post(
    "/runs/{run_id}/approvals/{task_id}", response_model=AgentRun, tags=["Agent"],
    dependencies=[Depends(require_operator)],
)
def decide_approval(
    run_id: str,
    task_id: str,
    payload: ApprovalDecision,
    background_tasks: BackgroundTasks,
) -> AgentRun:
    try:
        run = runtime.approve(run_id, task_id, payload.approved)
    except (RunNotFoundError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if payload.approved:
        background_tasks.add_task(runtime.run, run.id)
    return run


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", "8000"))
    uvicorn.run("api.main:app", host=host, port=port, reload=False)
