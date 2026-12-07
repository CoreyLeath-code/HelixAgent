"""Local-filesystem execution ownership; never expire a live owner's lock."""

from __future__ import annotations

import errno
import hashlib
import os
import threading
from contextlib import contextmanager
from pathlib import Path


class ExecutionBusy(ValueError):
    """Another executor owns the lock stripe."""


class ExecutionOwnership:
    def __init__(self, database: str) -> None:
        self.directory = None if database == ":memory:" else Path(
            str(Path(database).resolve()) + ".locks"
        )
        self._stripes = tuple(threading.Lock() for _ in range(64))

    @contextmanager
    def acquire(self, run_id: str):
        stripe = int.from_bytes(hashlib.sha256(run_id.encode()).digest()[:4], "big") % 64
        lock = self._stripes[stripe]
        if not lock.acquire(blocking=False):
            raise ExecutionBusy("Execution ownership busy")
        try:
            if self.directory is None:
                yield
                return
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = self.directory / f"{stripe}.lock"
            # Lock files are permanent. Unlinking a live file could split ownership.
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    try:
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    except OSError as exc:
                        if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                            raise
                        raise ExecutionBusy("Execution ownership busy") from exc
                else:
                    import fcntl

                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError as exc:
                        raise ExecutionBusy("Execution ownership busy") from exc
                yield
            finally:
                # Closing the descriptor releases ownership, including on process exit.
                os.close(fd)
        finally:
            lock.release()
