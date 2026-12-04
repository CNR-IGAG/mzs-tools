# -----------------------------------------------------------------------------
# Copyright (C) 2018-2026, CNR-IGAG LabGIS <labgis@igag.cnr.it>
# Copyright (C) 2027, F. Pennica, G. Cosentino
# This file is part of MzS Tools.
#
# MzS Tools is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# MzS Tools is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with MzS Tools.  If not, see <https://www.gnu.org/licenses/>.
# -----------------------------------------------------------------------------

import contextlib
from collections.abc import Callable
from functools import partial

from qgis.core import QgsApplication, QgsTask


class TaskSequence:
    """Run QGIS tasks one at a time: each task is submitted when the previous one has ended.

    The QGIS task manager (3.44, 4.x) keeps the pointer to the thread pool runnable of a task after the
    pool has deleted it, and calls ``QThreadPool.tryTake()`` with it when it handles the status changes
    of the task. A runnable created for another task in the meantime can get the same address: while it
    waits in the pool queue, ``tryTake()`` removes it, and that task stays queued forever. Subtasks with
    dependencies and tasks submitted while other tasks end hit this race. ``taskCompleted`` and
    ``taskTerminated`` are emitted after the task manager has handled the end of a task, so a task
    submitted from them is not affected by the previous ones.

    ``on_task_ended(task, ok)`` is called when a task ends (``ok`` is False if it failed or was
    cancelled), ``on_all_ended()`` after the last one. A failed task does not stop the sequence.
    """

    def __init__(
        self,
        tasks: list[QgsTask],
        on_task_ended: Callable[[QgsTask, bool], None],
        on_all_ended: Callable[[], None],
    ):
        self._tasks = list(tasks)
        self._on_task_ended = on_task_ended
        self._on_all_ended = on_all_ended
        self._next = 0
        self._current: QgsTask | None = None
        self._cancelled = False

    def start(self) -> None:
        self._submit_next()

    def cancel(self) -> None:
        """Cancel the running task and do not start the following ones (no callback is called)."""
        self._cancelled = True
        if self._current is not None:
            with contextlib.suppress(RuntimeError):  # already deleted by the task manager
                self._current.cancel()

    def _submit_next(self) -> None:
        if self._next == len(self._tasks):
            self._current = None
            self._on_all_ended()
            return
        task = self._tasks[self._next]
        self._next += 1
        task.taskCompleted.connect(partial(self._task_ended, task, True))
        task.taskTerminated.connect(partial(self._task_ended, task, False))
        self._current = task
        QgsApplication.taskManager().addTask(task)

    def _task_ended(self, task: QgsTask, ok: bool) -> None:
        if self._cancelled:
            return
        self._on_task_ended(task, ok)
        self._submit_next()
