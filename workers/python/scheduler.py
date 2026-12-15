"""Bounded stage queue for a single local worker."""

import os
import tempfile
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock
from typing import Literal

Backend = Literal["cpu", "cuda"]
Status = Literal["queued", "running", "succeeded", "cancelled", "failed"]
StageWork = Callable[[Path, Callable[[], None]], None]
LoadStage = Callable[[], AbstractContextManager[StageWork]]


class CudaOutOfMemory(Exception):
    """CUDA reported an allocation failure for this attempt."""


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Stage:
    cpu: LoadStage
    cuda: LoadStage | None = None
    cuda_bytes: int = 0

    def __post_init__(self):
        if type(self.cuda_bytes) is not int or self.cuda_bytes < 0:
            raise ValueError("invalid VRAM estimate")
        if self.cuda is not None and self.cuda_bytes == 0:
            raise ValueError("CUDA stages require a positive VRAM estimate")


@dataclass
class Job:
    status: Status = field(default="queued", init=False)
    backend: Backend | None = field(default=None, init=False)
    downgrade: str | None = field(default=None, init=False)
    failure: str | None = field(default=None, init=False)
    _cancelled: Event = field(default_factory=Event, init=False, repr=False)
    _publish_lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def cancel(self) -> bool:
        """Return false if the job has already reached a terminal state."""
        with self._publish_lock:
            if self.status in ("succeeded", "cancelled", "failed"):
                return False
            self._cancelled.set()
            return True

    def checkpoint(self) -> None:
        if self._cancelled.is_set():
            raise Cancelled


class Scheduler:
    """One running attempt at a time, plus at most capacity waiting jobs."""

    def __init__(self, capacity: int, *, cuda_free_bytes: Callable[[], int | None] | None = None,
                 vram_limit_bytes: int = 0, reserve_bytes: int = 0):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("queue capacity must be positive")
        if any(type(n) is not int or n < 0 for n in (vram_limit_bytes, reserve_bytes)):
            raise ValueError("invalid VRAM budget")
        self._waiting: Queue[tuple[Stage, Path, Job]] = Queue(maxsize=capacity)
        self._consumer = Lock()
        self._cuda_free_bytes = cuda_free_bytes
        self._limit = vram_limit_bytes
        self._reserve = reserve_bytes

    def submit(self, stage: Stage, destination: Path) -> Job:
        """Queue a stage or raise queue.Full. Destination is supervisor-owned."""
        job = Job()
        self._waiting.put_nowait((stage, Path(destination), job))
        return job

    def run_next(self) -> Job | None:
        with self._consumer:
            try:
                stage, destination, job = self._waiting.get_nowait()
            except Empty:
                return None
            try:
                self._run(stage, destination, job)
            finally:
                self._waiting.task_done()
            return job

    def _run(self, stage: Stage, destination: Path, job: Job) -> None:
        job.status = "running"
        try:
            job.checkpoint()
            if stage.cuda is not None:
                try:
                    free = self._cuda_free_bytes() if self._cuda_free_bytes else None
                except CudaOutOfMemory:
                    free = None
                    job.downgrade = "cuda_oom"
                except OSError:
                    free = None
                if free is None:
                    job.downgrade = job.downgrade or "cuda_unavailable"
                elif stage.cuda_bytes > min(self._limit, max(0, free - self._reserve)):
                    job.downgrade = "cuda_budget"
                else:
                    try:
                        self._attempt("cuda", stage.cuda, destination, job)
                        return
                    except CudaOutOfMemory:
                        job.downgrade = "cuda_oom"
            self._attempt("cpu", stage.cpu, destination, job)
        except Cancelled:
            job.status = "cancelled"
        except Exception as exc:
            with job._publish_lock:
                if job._cancelled.is_set():
                    job.status = "cancelled"
                else:
                    job.failure = ("out_of_memory" if isinstance(exc, (MemoryError, CudaOutOfMemory))
                                   else "io_error" if isinstance(exc, OSError) else "stage_error")
                    job.status = "failed"

    @staticmethod
    def _attempt(backend: Backend, load: LoadStage, destination: Path, job: Job) -> None:
        job.checkpoint()
        job.backend = backend
        fd, name = tempfile.mkstemp(prefix=".chehra-", suffix=".partial", dir=destination.parent)
        staged = Path(name)
        try:
            os.close(fd)
            with load() as work:
                job.checkpoint()
                work(staged, job.checkpoint)
                job.checkpoint()
            with staged.open("r+b") as output:
                os.fsync(output.fileno())
            with job._publish_lock:
                job.checkpoint()
                os.replace(staged, destination)
                job.status = "succeeded"
        finally:
            staged.unlink(missing_ok=True)
