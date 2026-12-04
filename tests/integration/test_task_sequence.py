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

import threading
import time

from qgis.core import QgsTask

from mzs_tools.tasks.task_sequence import TaskSequence


class RecordingTask(QgsTask):
    """Task recording its run in a shared journal, optionally failing or waiting to be cancelled."""

    def __init__(self, name: str, journal: dict, result: bool = True, wait_cancel: bool = False):
        super().__init__(name, QgsTask.Flag.CanCancel)
        self.name = name
        self.journal = journal
        self.result = result
        self.wait_cancel = wait_cancel

    def run(self):
        with self.journal["lock"]:
            self.journal["running"] += 1
            self.journal["max_running"] = max(self.journal["max_running"], self.journal["running"])
            self.journal["started"].append(self.name)
        if self.wait_cancel:
            while not self.isCanceled():
                time.sleep(0.01)
        else:
            time.sleep(0.05)
        with self.journal["lock"]:
            self.journal["running"] -= 1
        return self.result and not self.isCanceled()


def new_journal() -> dict:
    return {"lock": threading.Lock(), "running": 0, "max_running": 0, "started": []}


def test_tasks_run_one_at_a_time_in_order_and_a_failure_does_not_stop_the_rest(qgis_app, qtbot):
    journal = new_journal()
    tasks = [
        RecordingTask("a", journal),
        RecordingTask("b", journal, result=False),
        RecordingTask("c", journal),
    ]
    ended = []
    all_ended = []
    sequence = TaskSequence(tasks, lambda task, ok: ended.append((task.name, ok)), lambda: all_ended.append(True))

    sequence.start()
    qtbot.waitUntil(lambda: bool(all_ended), timeout=10_000)

    assert journal["started"] == ["a", "b", "c"]
    assert journal["max_running"] == 1
    assert ended == [("a", True), ("b", False), ("c", True)]
    assert all_ended == [True]


def test_cancel_stops_the_running_task_and_the_following_ones(qgis_app, qtbot):
    journal = new_journal()
    tasks = [RecordingTask("a", journal, wait_cancel=True), RecordingTask("b", journal)]
    ended = []
    all_ended = []
    sequence = TaskSequence(tasks, lambda task, ok: ended.append((task.name, ok)), lambda: all_ended.append(True))

    sequence.start()
    qtbot.waitUntil(lambda: journal["started"] == ["a"], timeout=10_000)
    sequence.cancel()
    qtbot.waitUntil(lambda: qgis_app.taskManager().countActiveTasks() == 0, timeout=10_000)
    qtbot.wait(200)

    assert journal["started"] == ["a"]
    assert ended == []
    assert all_ended == []
