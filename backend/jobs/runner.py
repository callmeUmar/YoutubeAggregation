"""Runs analysis jobs one at a time on a background thread.

One worker, because the sentiment model already uses every CPU core. Further
jobs wait in the queue with status "queued".

Shutdown is cooperative: `shutdown()` sets `stopping`, and the running job
raises `JobCancelled` at its next progress update (within one batch). Queued
jobs are dropped. Both are marked as failed at the next startup (see
`pipeline.recover_interrupted`).
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

log = logging.getLogger(__name__)


class JobCancelled(Exception):
    """The server is shutting down; stop the job."""


class JobRunner:
    def __init__(self, inline: bool = False) -> None:
        """`inline=True` runs each job synchronously inside `submit` (tests)."""
        self.stopping = threading.Event()
        self._executor = None if inline else ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis-job")

    def submit(self, job: Callable[..., None], *args: object) -> None:
        if self._executor is None:
            job(*args)
            return
        self._executor.submit(job, *args).add_done_callback(_log_crash)

    def check(self) -> None:
        if self.stopping.is_set():
            raise JobCancelled

    def shutdown(self) -> None:
        self.stopping.set()
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)


def _log_crash(future: Future[None]) -> None:
    if not future.cancelled() and future.exception() is not None:
        log.error("analysis job crashed", exc_info=future.exception())
