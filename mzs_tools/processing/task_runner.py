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

"""Run MzS Tools QgsTasks synchronously, wired to a processing feedback."""

from qgis.core import QgsProcessingException, QgsProcessingFeedback, QgsTask


class ProcessingCanceled(QgsProcessingException):
    """The user canceled the algorithm while a project was being processed."""


def scale_progress(progress_range: tuple[float, float], fraction: float) -> float:
    """Map fraction (0-1) to the progress_range (start, end) of the overall feedback progress (0-100)."""
    start, end = progress_range
    return start + (end - start) * fraction


def run_task(
    task: QgsTask, feedback: QgsProcessingFeedback, progress_range: tuple[float, float] = (0.0, 100.0)
) -> bool:
    """Run the task in the calling thread, forwarding the cancellation and the progress of the feedback.

    QgsTask.run() is called directly (finished() is not, as it re-raises the task exception): the feedback
    cancellation is forwarded to the task, so that the task stops at its next isCanceled() check, and the task
    progress (0-100) is mapped to progress_range of the feedback.

    Returns:
        the result of task.run(). A canceled task returns False: check feedback.isCanceled().
    """

    def on_progress(progress: float) -> None:
        feedback.setProgress(scale_progress(progress_range, progress / 100))

    task.progressChanged.connect(on_progress)
    feedback.canceled.connect(task.cancel)
    try:
        return task.run()
    finally:
        feedback.canceled.disconnect(task.cancel)
        task.progressChanged.disconnect(on_progress)
