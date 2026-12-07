# api/main.py

"""
HelixAgent FastAPI Application
-------------------------------
Main API entrypoint. Mounts monitoring (Prometheus + OpenTelemetry) and
exposes core routes for agent inference.
"""

import os
import sqlite3

from fastapi import Depends, FastAPI, HTTPException, status
from starlette.background import BackgroundTask
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agent.autonomy.models import AgentRun
from agent.autonomy.runtime import AutonomousRuntime
from agent.autonomy.store import RunNotFoundError
from agent.version import get_version
from api.admission import Admission, BodyLimitMiddleware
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
app.add_middleware(BodyLimitMiddleware)
admission = Admission()


class PredictRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4_000)


class RunRequest(BaseModel):
    objective: str = Field(min_length=1, max_length=4_000)
    max_iterations: int = Field(default=12, ge=1, le=100)
    tool_budget: int = Field(default=10, ge=1, le=100)


class ApprovalDecision(BaseModel):
    approved: bool


runtime = AutonomousRuntime()


class AdmittedResponse(JSONResponse):
    """Own admission until response and background execution have finished."""

    def __init__(self, run, reservation, status_code, execute):
        self.reservation = reservation
        super().__init__(
            run.model_dump(mode="json"),
            status_code=status_code,
            background=BackgroundTask(runtime.run, run.id) if execute else None,
        )

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.reservation.__exit__(None, None, None)


def _schedule(operation, status_code=200, *, execute=True):
    reservation = admission.reserve()
    reservation.__enter__()
    try:
        run = operation()
        return AdmittedResponse(run, reservation, status_code, execute)
    except BaseException:
        reservation.__exit__(None, None, None)
        raise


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
    with admission.reserve():
        run = runtime.submit(payload.prompt)
        completed = runtime.run(run.id)
    if completed.error:
        raise HTTPException(status_code=503, detail={"run_id": run.id, "error": completed.error})
    return {"run_id": run.id, "status": completed.status, "result": completed.final_output}


@app.post(
    "/runs", response_model=AgentRun, status_code=status.HTTP_202_ACCEPTED,
    tags=["Agent"], dependencies=[Depends(require_run_access)],
)
def create_run(payload: RunRequest) -> JSONResponse:
    """Admit, persist and execute a run within bounded service capacity."""
    return _schedule(
        lambda: runtime.submit(
            payload.objective,
            max_iterations=payload.max_iterations,
            tool_budget=payload.tool_budget,
        ),
        status.HTTP_202_ACCEPTED,
    )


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
        with admission.reserve():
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
) -> JSONResponse:
    try:
        return _schedule(
            lambda: runtime.approve(run_id, task_id, payload.approved),
            execute=payload.approved,
        )
    except (RunNotFoundError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", "8000"))
    uvicorn.run("api.main:app", host=host, port=port, reload=False)
