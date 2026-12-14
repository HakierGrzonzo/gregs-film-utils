"""Run slow work (analysis, export) off the GUI thread."""

from collections.abc import Callable
from logging import getLogger
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

logger = getLogger(__name__)


class Task(QObject):
    """Emits on the GUI thread: the QObject lives there, so signals emitted
    from the pool thread are queued to it."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str, int, int)

    def __init__(self, fn: Callable[..., Any], *args: Any, report: bool) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.report = report

    def _run(self) -> None:
        try:
            if self.report:
                result = self.fn(*self.args, progress=self.progress.emit)
            else:
                result = self.fn(*self.args)
        except Exception as error:
            logger.exception("Background task failed")
            self.failed.emit(str(error) or type(error).__name__)
        else:
            self.done.emit(result)


class _Runnable(QRunnable):
    def __init__(self, task: Task) -> None:
        super().__init__()
        self.task = task

    def run(self) -> None:
        self.task._run()


_running: set[Task] = set()


def run_task(
    fn: Callable[..., Any],
    *args: Any,
    on_done: Callable[[Any], None],
    on_failed: Callable[[str], None],
    on_progress: Callable[[str, int, int], None] | None = None,
) -> Task:
    """Call fn(*args) on the thread pool. With on_progress, fn also gets a
    ``progress(stage, done, total)`` keyword argument."""
    task = Task(fn, *args, report=on_progress is not None)
    _running.add(task)  # keep it alive until it reports back

    def finish(callback, value):
        _running.discard(task)
        callback(value)

    task.done.connect(lambda result: finish(on_done, result))
    task.failed.connect(lambda message: finish(on_failed, message))
    if on_progress is not None:
        task.progress.connect(on_progress)
    QThreadPool.globalInstance().start(_Runnable(task))
    return task
