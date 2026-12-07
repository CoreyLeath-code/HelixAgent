"""Single-process recovery worker for durably accepted API runs."""

from __future__ import annotations

import logging
import threading

from fastapi import HTTPException

from agent.autonomy.runtime import AutonomousRuntime
from api.admission import Admission

logger = logging.getLogger(__name__)


class DispatchWorker:
    def __init__(self, runtime: AutonomousRuntime, admission: Admission) -> None:
        self.runtime = runtime
        self.admission = admission
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._loop, name="helix-dispatch", daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._thread.join(timeout)
        if self._thread.is_alive():
            logger.warning("Dispatch worker still executing at shutdown")

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                for run_id in self.runtime.store.queued_ids():
                    if self._stop.is_set():
                        return
                    try:
                        with self.admission.reserve():
                            self.runtime.run(run_id)
                    except HTTPException as exc:
                        if exc.status_code != 503:
                            raise
                        break
            except Exception:  # noqa: BLE001 - keep durable work for a later attempt
                # Do not log user prompts or raw checkpoint contents.
                logger.warning("Dispatch iteration failed; durable queue retained")
            self._stop.wait(0.25)
