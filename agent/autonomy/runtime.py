"""Budgeted plan/execute/observe/critique/replan autonomous control loop."""

from __future__ import annotations

import hashlib
import json
import threading

from agent.autonomy.models import (
    AgentRun,
    ApprovalRequest,
    GoalSpec,
    RiskLevel,
    RunStatus,
    Task,
    TaskStatus,
    utc_now,
)
from agent.autonomy.ownership import ExecutionBusy
from agent.autonomy.rag import refine_query, retrieve, synthesize, unique_hits
from agent.autonomy.rag_models import RagConfig, RagGenerator
from agent.autonomy.planning import Planner, RuleBasedPlanner
from agent.autonomy.store import SQLiteRunStore
from agent.autonomy.tools import ToolRegistry, ToolSpec
from agent.telemetry.events import AgentEvent, EventType
from agent.telemetry.firehose import build_event_sink_from_env
from agent.telemetry.sink import EventSink


class AutonomousRuntime:
    def __init__(
        self,
        *,
        planner: Planner | None = None,
        registry: ToolRegistry | None = None,
        store: SQLiteRunStore | None = None,
        event_sink: EventSink | None = None,
        rag_generator: RagGenerator | None = None,
    ) -> None:
        self.planner = planner or RuleBasedPlanner()
        if registry is not None and rag_generator is not None:
            raise ValueError("Configure the RAG generator on the custom tool registry instead")
        self.registry = registry or self._default_registry(rag_generator)
        self.store = store or SQLiteRunStore()
        self.event_sink = event_sink or build_event_sink_from_env()
        # Fixed stripes bound lock memory even for arbitrary/nonexistent run IDs.
        # Collisions serialize unrelated runs; this is not a distributed lease.
        self._run_locks = tuple(threading.Lock() for _ in range(64))

    @staticmethod
    def _default_registry(rag_generator: RagGenerator | None = None) -> ToolRegistry:
        from agent.agent_core import cosine_sim
        from agent.tools.web_search import search_and_summarize

        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="web_search",
                description="Search public web results",
                handler=lambda args: search_and_summarize(
                    str(args["query"]), int(args.get("max_results", 5))
                ),
                timeout_seconds=20,
            )
        )
        registry.register(
            ToolSpec(
                name="vector_similarity",
                description="Calculate cosine similarity",
                handler=lambda args: cosine_sim(args["left"], args["right"]),
            )
        )
        registry.register(
            ToolSpec(
                name="synthesize",
                description="Produce a deterministic evidence summary",
                handler=lambda args: "Goal: "
                + str(args["goal"])
                + "\nEvidence:\n"
                + "\n".join(str(item) for item in args.get("observations", [])),
            )
        )
        registry.register(ToolSpec("rag_retrieve", retrieve, "Retrieve run-local knowledge"))
        registry.register(ToolSpec(
            "rag_synthesize",
            lambda args: synthesize(args, generator=rag_generator),
            "Generate cited evidence extracts or a validated adapter response",
        ))
        return registry

    def _emit(
        self,
        event_type: EventType,
        run: AgentRun,
        *,
        task: Task | None = None,
        risk: RiskLevel | None = None,
        duration_ms: float | None = None,
        plan_size: int | None = None,
    ) -> None:
        event = AgentEvent(
            event_type=event_type,
            run_id=run.id,
            status=run.status,
            task_id=task.id if task else None,
            tool=task.tool if task else None,
            risk=risk if risk is not None else (task.risk if task else None),
            attempt=task.attempts if task else None,
            iteration=run.iterations,
            tool_calls=run.tool_calls,
            plan_size=plan_size,
            duration_ms=duration_ms,
        )
        try:
            self.event_sink.emit(event)
        except Exception:  # noqa: BLE001 - telemetry cannot change runtime correctness
            return

    def submit(
        self, objective: str, *, max_iterations: int = 12, tool_budget: int = 10,
        enqueue: bool = False, idempotency_key: str | None = None,
        owner: str | None = None, rag: RagConfig | None = None,
    ) -> AgentRun:
        run = AgentRun(
            goal=GoalSpec(objective=objective, rag=rag),
            owner=owner,
            max_iterations=max_iterations,
            tool_budget=tool_budget,
        )
        run.plan = self.planner.create_plan(run.goal)
        fingerprint = None
        if idempotency_key is not None:
            fingerprint_inputs = [objective, max_iterations, tool_budget]
            if run.goal.rag is not None:
                fingerprint_inputs.append(run.goal.rag.model_dump(mode="json"))
            payload = json.dumps(
                fingerprint_inputs, ensure_ascii=True,
                separators=(",", ":"),
            )
            fingerprint = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        run, created = self.store.create(
            run, enqueue=enqueue, idempotency_key=idempotency_key, fingerprint=fingerprint,
        )
        if created:
            self._emit(EventType.RUN_SUBMITTED, run)
            self._emit(EventType.PLAN_CREATED, run, plan_size=len(run.plan))
        return run

    def _lock_for_run(self, run_id: str) -> threading.Lock:
        return self._run_locks[hash(run_id) % len(self._run_locks)]

    def run(self, run_id: str) -> AgentRun:
        """Execute or reconcile only while holding local database ownership."""

        with self._lock_for_run(run_id):
            try:
                with self.store.ownership.acquire(run_id):
                    return self._run_locked(run_id)
            except ExecutionBusy:
                # A competing owner is still active. Never reconcile its checkpoint.
                return self.store.get(run_id)

    def _run_locked(self, run_id: str) -> AgentRun:
        run = self.store.get(run_id)
        if run.status in (RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.WAITING_APPROVAL):
            return run
        if run.status == RunStatus.RUNNING:
            # A surviving running checkpoint has an uncertain execution outcome.
            # Never replay it automatically, even for a legacy checkpoint.
            if run.current_task < len(run.plan):
                task = run.plan[run.current_task]
                if task.status == TaskStatus.RUNNING:
                    task.status = TaskStatus.FAILED
            run.status = RunStatus.FAILED
            run.error = "Interrupted run; reconcile external effects before submitting a new run"
            self.store.save(run)
            self._emit(EventType.RUN_FAILED, run)
            return run

        is_resume = any(item.approved is True for item in run.approvals)
        run.status = RunStatus.RUNNING
        self.store.save(run)
        self._emit(EventType.RUN_RESUMED if is_resume else EventType.RUN_STARTED, run)

        while run.current_task < len(run.plan):
            if run.iterations >= run.max_iterations or run.tool_calls >= run.tool_budget:
                run.status = RunStatus.FAILED
                run.error = "Autonomy budget exhausted before the goal was satisfied"
                self.store.save(run)
                self._emit(EventType.RUN_BUDGET_EXHAUSTED, run)
                self._emit(EventType.RUN_FAILED, run)
                return run

            task = run.plan[run.current_task]
            try:
                spec = self.registry.get(task.tool)
            except KeyError as exc:
                run.status = RunStatus.FAILED
                run.error = str(exc)
                self.store.save(run)
                self._emit(EventType.RUN_FAILED, run, task=task)
                return run
            if spec.risk != RiskLevel.READ_ONLY and not self._is_approved(run, task.id):
                created_request = False
                if not any(item.task_id == task.id for item in run.approvals):
                    run.approvals.append(
                        ApprovalRequest(
                            task_id=task.id,
                            tool=task.tool,
                            risk=spec.risk,
                            reason=f"{task.tool} can modify external state",
                        )
                    )
                    created_request = True
                run.status = RunStatus.WAITING_APPROVAL
                self.store.save(run)
                if created_request:
                    self._emit(EventType.APPROVAL_REQUESTED, run, task=task, risk=spec.risk)
                return run

            task.status = TaskStatus.RUNNING
            task.attempts += 1
            run.iterations += 1
            run.tool_calls += 1
            if task.tool == "synthesize":
                task.arguments["observations"] = [
                    item.output for item in run.observations if item.success
                ]
            # Persist the consumed budget and intent before invoking any handler.
            self.store.save(run)
            self._emit(EventType.TASK_STARTED, run, task=task, risk=spec.risk)
            observation = self.registry.execute(self._prepare_rag_task(run, task))
            run.observations.append(observation)

            if observation.success:
                task.status = TaskStatus.COMPLETED
                run.current_task += 1
                self._refine_rag_plan(run, task)
                self.store.save(run)
                self._emit(
                    EventType.TASK_COMPLETED,
                    run,
                    task=task,
                    risk=spec.risk,
                    duration_ms=observation.duration_ms,
                )
            elif spec.risk == RiskLevel.READ_ONLY and task.attempts < task.max_attempts:
                task.status = TaskStatus.PENDING
                run.plan = self.planner.replan(run, task)
                self.store.save(run)
                self._emit(
                    EventType.TASK_RETRY,
                    run,
                    task=task,
                    risk=spec.risk,
                    duration_ms=observation.duration_ms,
                )
            else:
                task.status = TaskStatus.FAILED
                run.status = RunStatus.FAILED
                run.error = observation.error
                self.store.save(run)
                self._emit(
                    EventType.TASK_FAILED,
                    run,
                    task=task,
                    risk=spec.risk,
                    duration_ms=observation.duration_ms,
                )
                self._emit(EventType.RUN_FAILED, run, task=task, risk=spec.risk)
                return run

        run.status = RunStatus.COMPLETED
        successful = [str(item.output) for item in run.observations if item.success]
        run.final_output = "\n".join(successful)
        if run.goal.rag is not None:
            result = next(
                (item.output for item in reversed(run.observations)
                 if item.success and item.tool == "rag_synthesize"), None,
            )
            if result is not None:
                run.final_output = result["answer"]
        self.store.save(run)
        self._emit(EventType.RUN_COMPLETED, run)
        return run

    @staticmethod
    def _rag_retrievals(run: AgentRun) -> list[dict]:
        return [
            item.output for item in run.observations
            if item.success and item.tool == "rag_retrieve"
        ]

    def _prepare_rag_task(self, run: AgentRun, task: Task) -> Task:
        """Hydrate only the execution copy; keep one corpus snapshot in the goal."""
        config = run.goal.rag
        if config is None or task.tool not in {"rag_retrieve", "rag_synthesize"}:
            return task
        retrievals = self._rag_retrievals(run)
        args = dict(task.arguments)
        if task.tool == "rag_retrieve":
            args.update(
                config=config.model_dump(mode="json"),
                exclude=[hit["citation"] for hit in unique_hits(retrievals)],
            )
        else:
            args.update(goal=run.goal.objective, retrievals=retrievals)
        return task.model_copy(update={"arguments": args})

    def _refine_rag_plan(self, run: AgentRun, completed: Task) -> None:
        """Critique evidence and insert a bounded read-only follow-up before synthesis."""
        config = run.goal.rag
        if (
            config is None or completed.tool != "rag_retrieve"
            or run.current_task >= len(run.plan)
            or run.plan[run.current_task].tool != "rag_synthesize"
        ):
            return
        # Reserve a tool call and iteration for the synthesis step.
        if min(run.tool_budget - run.tool_calls, run.max_iterations - run.iterations) < 2:
            return
        query = refine_query(run.goal.objective, self._rag_retrievals(run), config.max_rounds)
        if query is not None:
            run.plan.insert(
                run.current_task,
                Task(
                    objective="Retrieve evidence for uncovered query terms",
                    tool="rag_retrieve",
                    arguments={"query": query},
                    expected_output="Additional cited source chunks",
                ),
            )

    def approve(
        self, run_id: str, task_id: str, approved: bool, *, enqueue: bool = False,
        actor: str = "internal",
    ) -> AgentRun:
        """Persist a decision without racing execution of the same run."""

        with self._lock_for_run(run_id), self.store.ownership.acquire(run_id):
            return self._approve_locked(run_id, task_id, approved, enqueue=enqueue, actor=actor)

    def _approve_locked(
        self, run_id: str, task_id: str, approved: bool, *, enqueue: bool, actor: str,
    ) -> AgentRun:
        run = self.store.get(run_id)
        if run.status != RunStatus.WAITING_APPROVAL:
            raise ValueError(f"Run {run_id} is not waiting for approval")
        request = next((item for item in run.approvals if item.task_id == task_id), None)
        if request is None:
            raise KeyError(f"No approval request for task {task_id}")
        if (
            run.current_task >= len(run.plan)
            or run.plan[run.current_task].id != task_id
            or request.approved is not None
        ):
            raise ValueError("Approval is not for the current pending task")
        request.approved = approved
        request.decided_by = actor
        request.decided_at = utc_now()
        task = run.plan[run.current_task]
        if not approved:
            run.status = RunStatus.FAILED
            run.error = f"Approval denied for {request.tool}"
        else:
            run.status = RunStatus.PENDING
        self.store.save(run, enqueue=enqueue and approved)
        self._emit(
            EventType.APPROVAL_APPROVED if approved else EventType.APPROVAL_DENIED,
            run,
            task=task,
            risk=request.risk,
        )
        if not approved:
            self._emit(EventType.RUN_FAILED, run, task=task, risk=request.risk)
        return run

    @staticmethod
    def _is_approved(run: AgentRun, task_id: str) -> bool:
        return any(item.task_id == task_id and item.approved is True for item in run.approvals)
