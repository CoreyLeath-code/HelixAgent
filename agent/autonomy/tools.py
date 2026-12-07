"""Governed tools with bounded in-flight execution and JSON output contracts."""

from __future__ import annotations

import json
import math
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any

from agent.autonomy.models import Observation, RiskLevel, Task

ToolHandler = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    handler: ToolHandler
    description: str
    risk: RiskLevel = RiskLevel.READ_ONLY
    timeout_seconds: float = 15.0


class ToolRegistry:
    def __init__(self, *, max_workers: int | None = None, max_output_bytes: int = 65536) -> None:
        workers = (
            int(os.getenv("HELIXAGENT_TOOL_WORKERS", "4"))
            if max_workers is None else max_workers
        )
        if not 1 <= workers <= 32 or not 1024 <= max_output_bytes <= 1048576:
            raise ValueError("Invalid tool execution limits")
        self._tools: dict[str, ToolSpec] = {}
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="helix-tool")
        self._slots = threading.BoundedSemaphore(workers)
        self.max_output_bytes = max_output_bytes

    def close(self) -> None:
        """Reject new execution; running handlers cannot be forcibly cancelled."""
        self._pool.shutdown(wait=False, cancel_futures=True)

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Tool already registered: {spec.name}")
        if not math.isfinite(spec.timeout_seconds) or spec.timeout_seconds <= 0:
            raise ValueError("Tool timeout must be positive and finite")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"Unknown tool: {name}") from exc

    def execute(self, task: Task) -> Observation:
        spec = self.get(task.tool)
        started = time.perf_counter()

        def result(*, success=False, output=None, error=None):
            return Observation(
                task_id=task.id, tool=task.tool, success=success,
                output=output, error=error,
                duration_ms=(time.perf_counter() - started) * 1_000,
            )

        # No waiting queue. Timed-out handlers keep their slot until they
        # actually finish, preventing retries from creating unbounded threads.
        if not self._slots.acquire(blocking=False):
            return result(error="Tool execution capacity exhausted")
        try:
            future = self._pool.submit(spec.handler, task.arguments)
        except RuntimeError:
            self._slots.release()
            return result(error="Tool executor is closed")
        future.add_done_callback(lambda _: self._slots.release())
        try:
            output = future.result(spec.timeout_seconds)
        except FutureTimeout:
            future.cancel()
            return result(error=f"Tool timed out after {spec.timeout_seconds:.1f}s")
        except Exception as exc:  # noqa: BLE001 - tool boundary normalizes failures
            return result(error=f"{type(exc).__name__}: {str(exc)[:512]}")
        try:
            encoded = json.dumps(output, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if len(encoded) > self.max_output_bytes:
                return result(error="Tool output exceeds JSON byte limit")
            # Normalize to JSON-native data before SQLite/Pydantic persistence.
            return result(success=True, output=json.loads(encoded))
        except (ValueError, TypeError, OverflowError, RecursionError):
            return result(error="Tool output is not valid finite JSON")
