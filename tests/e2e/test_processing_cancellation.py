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

import shutil

import pytest
from qgis.core import QgsApplication, QgsProcessingContext, QgsProcessingFeedback, QgsTask

from mzs_tools.processing import standard_project_export, standard_project_import
from mzs_tools.processing.task_runner import ProcessingCanceled, run_task


class CountingTask(QgsTask):
    """Task that reports the progress of each step and cancels the feedback at a given step."""

    def __init__(self, steps: int, cancel_at: int | None = None, feedback: QgsProcessingFeedback | None = None):
        super().__init__("counting", QgsTask.Flag.CanCancel)
        self.steps = steps
        self.cancel_at = cancel_at
        self.feedback = feedback
        self.iterations = 0
        self.exception = None

    def run(self):
        for i in range(self.steps):
            if self.isCanceled():
                return False
            if i == self.cancel_at:
                self.feedback.cancel()
            self.iterations += 1
            self.setProgress((i + 1) * 100 / self.steps)
        return True


def test_run_task_forwards_cancellation(qgis_app):
    feedback = QgsProcessingFeedback()
    task = CountingTask(10, cancel_at=3, feedback=feedback)

    assert run_task(task, feedback) is False

    assert task.isCanceled()
    # stopped at the step following the cancellation instead of running to the end
    assert task.iterations == 4


def test_run_task_maps_progress_to_range_and_disconnects(qgis_app):
    feedback = QgsProcessingFeedback()
    progress = []
    feedback.progressChanged.connect(progress.append)
    task = CountingTask(4)

    assert run_task(task, feedback, (50.0, 100.0)) is True

    assert progress == [62.5, 75.0, 87.5, 100.0]
    # the task is not connected to the feedback anymore
    feedback.cancel()
    assert not task.isCanceled()
    task.setProgress(10)
    assert progress[-1] == 100.0


@pytest.fixture
def cancel_on_first_task(monkeypatch):
    """Cancel the feedback while the first task runs and record which tasks run."""
    state = {"ran": [], "canceled_inside": None, "feedback": None}

    def patch(task_classes):
        first = task_classes[0]

        def fake_run(self):
            state["ran"].append(type(self).__name__)
            if type(self) is first:
                state["feedback"].cancel()
                state["canceled_inside"] = self.isCanceled()
            return not self.isCanceled()

        for cls in task_classes:
            monkeypatch.setattr(cls, "run", fake_run)

    state["patch"] = patch
    return state


def test_export_project_cancel_stops_next_tasks(
    mzs_provider, base_project_path_current_imported, tmp_path, cancel_on_first_task
):
    state = cancel_on_first_task
    state["feedback"] = feedback = QgsProcessingFeedback()
    state["patch"](
        (
            standard_project_export.ExportSitiLineariTask,
            standard_project_export.ExportSitiPuntualiTask,
            standard_project_export.ExportProjectFilesTask,
        )
    )

    with pytest.raises(ProcessingCanceled):
        standard_project_export.export_project_to_standard(
            base_project_path_current_imported / "progetto_MS.qgz",
            tmp_path / "out",
            indagini_format="sqlite",
            feedback=feedback,
        )

    assert state["canceled_inside"] is True  # the feedback cancellation reached the running task
    assert state["ran"] == ["ExportSitiLineariTask"]


def test_export_progress_is_reported(mzs_provider, base_project_path_current_imported, tmp_path):
    feedback = QgsProcessingFeedback()
    progress = []
    feedback.progressChanged.connect(progress.append)

    result = standard_project_export.export_project_to_standard(
        base_project_path_current_imported / "progetto_MS.qgz",
        tmp_path / "out",
        indagini_format="sqlite",
        feedback=feedback,
        progress_range=(20.0, 60.0),
    )

    assert result.status == standard_project_export.EXPORT_STATUS_EXPORTED
    assert len(progress) > 3
    assert progress == sorted(progress)
    assert progress[0] >= 20.0
    assert progress[-1] <= 60.0
    assert progress[-1] > 50.0


def test_import_cancel_stops_next_tasks_and_removes_project(
    mzs_provider, standard_project_path, tmp_path, cancel_on_first_task
):
    state = cancel_on_first_task
    state["feedback"] = feedback = QgsProcessingFeedback()
    state["patch"](
        (
            standard_project_import.ImportSitiPuntualiTask,
            standard_project_import.ImportSitiLineariTask,
            standard_project_import.ImportShapefileTask,
        )
    )
    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(ProcessingCanceled):
        standard_project_import.import_standard_project(
            standard_project_path,
            out,
            cod_istat=None,
            indagini_source="sqlite",
            mdb_password=None,
            csv_dir=None,
            study_author=None,
            author_email=None,
            comuni_names=standard_project_import.load_comuni_names(),
            feedback=feedback,
        )

    assert state["canceled_inside"] is True
    assert state["ran"] == ["ImportSitiPuntualiTask"]
    # the incomplete project does not block the next run
    assert list(out.iterdir()) == []


def test_export_in_folder_cancel_is_not_a_failure(
    mzs_provider, base_project_path_current_imported, tmp_path, cancel_on_first_task
):
    shutil.copytree(base_project_path_current_imported, tmp_path / "more" / "copy")
    state = cancel_on_first_task
    state["patch"]((standard_project_export.ExportSitiLineariTask,))
    out = tmp_path / "out"

    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:export_projects_in_folder_to_standard")
    feedback = QgsProcessingFeedback()
    state["feedback"] = feedback
    results, ok = alg.run(
        {"INPUT_FOLDER": str(tmp_path), "OUTPUT_FOLDER": str(out)},
        QgsProcessingContext(),
        feedback,
        catchExceptions=False,
    )

    assert ok
    assert results["FAILED_COUNT"] == 0
    assert results["EXPORTED_COUNT"] == 0
    # the second project is never started
    assert state["ran"] == ["ExportSitiLineariTask"]
