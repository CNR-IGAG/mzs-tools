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

"""Integration tests for ExportDataTaskManager lifecycle logic.

These tests verify task-tracking, signal handling, progress reporting,
cancellation, and logger cleanup using mocked QGIS dependencies — no full
project is needed.
"""

import logging
from unittest.mock import MagicMock, patch

import pytest
from qgis.core import Qgis, QgsApplication, QgsTask
from qgis.PyQt.QtWidgets import QProgressBar

from mzs_tools.tasks.export_data_task_manager import ExportDataTaskManager

# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_message_bar():
    """A Mock that acts as the QGIS message bar."""
    bar = MagicMock()
    return bar


@pytest.fixture
def manager_with_mock_iface(tmp_path, mock_message_bar):
    """ExportDataTaskManager with mocked iface, prj_manager and log_file_path."""
    with (
        patch("mzs_tools.tasks.export_data_task_manager.MzSProjectManager") as mock_prj_cls,
        patch("mzs_tools.tasks.export_data_task_manager.iface") as mock_iface,
    ):
        mock_iface.messageBar.return_value = mock_message_bar

        mock_prj = MagicMock()
        mock_prj.project_path = tmp_path
        mock_prj_cls.instance.return_value = mock_prj

        mgr = ExportDataTaskManager(
            output_path=tmp_path / "out",
            indagini_output_format="sqlite",
            standard_version_string="S42",
            cdi_tabelle_model_file="CdI_Tabelle_4.2.mdb",
            debug_mode=False,
        )

        # Provide a real progress bar and a stub log file
        mgr.progress_bar = QProgressBar()
        log_file = tmp_path / "test_export.log"
        log_file.write_text("test log content", encoding="utf-8")
        mgr.log_file_path = log_file
        mgr.progress_item = MagicMock()

        yield mgr


# ---------------------------------------------------------------------------
# Constructor
# ---------------------------------------------------------------------------


def test_task_manager_init(tmp_path):
    """Constructor stores all parameters and initialises tracking state."""
    with (
        patch("mzs_tools.tasks.export_data_task_manager.MzSProjectManager"),
        patch("mzs_tools.tasks.export_data_task_manager.iface"),
    ):
        mgr = ExportDataTaskManager(
            output_path=tmp_path / "out",
            indagini_output_format="mdb",
            standard_version_string="S42",
            cdi_tabelle_model_file="CdI_Tabelle_4.2.mdb",
            debug_mode=True,
        )

    assert mgr.output_path == tmp_path / "out"
    assert mgr.indagini_output_format == "mdb"
    assert mgr.standard_version_string == "S42"
    assert mgr.cdi_tabelle_model_file == "CdI_Tabelle_4.2.mdb"
    assert mgr.debug_mode is True
    assert mgr._sequence is None
    assert mgr._task_failed is False
    assert mgr.progress_bar is None
    assert mgr.log_file_path is None
    assert mgr.file_handler is None


# ---------------------------------------------------------------------------
# Task tracking / finalization
# ---------------------------------------------------------------------------


def test_all_tasks_done_success(manager_with_mock_iface, mock_message_bar):
    """When all tasks complete without failure, Success level message is shown."""
    mgr = manager_with_mock_iface

    mgr._on_task_ended(MagicMock(spec=QgsTask), True)
    mgr._on_task_ended(MagicMock(spec=QgsTask), True)
    mgr._on_all_tasks_done()

    # only the own progress message is removed: the message bar is shared with QGIS and other plugins
    mock_message_bar.popWidget.assert_called_once_with(mgr.progress_item)
    mock_message_bar.clearWidgets.assert_not_called()
    call_kwargs = mock_message_bar.pushMessage.call_args
    assert call_kwargs.kwargs["level"] == Qgis.MessageLevel.Success
    assert mgr._task_failed is False
    assert mgr.finished is True


def test_all_tasks_done_with_failure(manager_with_mock_iface, mock_message_bar):
    """A failed task, even if followed by a successful one, gives a Warning level message."""
    mgr = manager_with_mock_iface

    mgr._on_task_ended(MagicMock(spec=QgsTask), False)
    mgr._on_task_ended(MagicMock(spec=QgsTask), True)
    mgr._on_all_tasks_done()

    assert mgr._task_failed is True
    call_kwargs = mock_message_bar.pushMessage.call_args
    assert call_kwargs.kwargs["level"] == Qgis.MessageLevel.Warning


# ---------------------------------------------------------------------------
# Progress bar
# ---------------------------------------------------------------------------


def test_on_tasks_progress_updates_bar(manager_with_mock_iface):
    """_on_tasks_progress sets progress_bar value from the signal payload."""
    mgr = manager_with_mock_iface
    assert mgr.progress_bar is not None

    mgr._on_tasks_progress(taskid=0, progress=42)
    assert mgr.progress_bar.value() == 42


def test_on_tasks_progress_no_bar_does_not_raise(manager_with_mock_iface):
    """_on_tasks_progress is safe when progress_bar is None."""
    mgr = manager_with_mock_iface
    mgr.progress_bar = None
    # Should not raise, thanks to contextlib.suppress
    mgr._on_tasks_progress(taskid=0, progress=75)


# ---------------------------------------------------------------------------
# cancel_tasks
# ---------------------------------------------------------------------------


def test_cancel_tasks_cancels_only_own_tasks(manager_with_mock_iface, mock_message_bar):
    """cancel_tasks cancels the export task sequence, never all the QGIS tasks, and shows a Warning."""
    mgr = manager_with_mock_iface
    mgr._sequence = MagicMock()

    with patch.object(QgsApplication.taskManager(), "cancelAll") as mock_cancel_all:
        mgr.cancel_tasks()
        mock_cancel_all.assert_not_called()
    mgr._sequence.cancel.assert_called_once()

    mock_message_bar.popWidget.assert_called_once_with(mgr.progress_item)
    mock_message_bar.clearWidgets.assert_not_called()
    call_kwargs = mock_message_bar.pushMessage.call_args
    assert call_kwargs.kwargs["level"] == Qgis.MessageLevel.Warning


def test_cancel_tasks_cleans_up_logger(manager_with_mock_iface, tmp_path):
    """cancel_tasks removes and closes the file handler."""
    mgr = manager_with_mock_iface
    log_path = tmp_path / "cancel_test.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    mgr.file_handler = handler
    mgr.file_logger.addHandler(handler)

    mgr.cancel_tasks()

    assert mgr.file_handler is None
    assert handler not in mgr.file_logger.handlers


# ---------------------------------------------------------------------------
# _disconnect_signals
# ---------------------------------------------------------------------------


def test_disconnect_signals_safe_to_call_multiple_times(manager_with_mock_iface):
    """_disconnect_signals can be called multiple times without RuntimeError."""
    mgr = manager_with_mock_iface
    # No tasks, no connections — should be a no-op
    mgr._disconnect_signals()
    mgr._disconnect_signals()  # second call must not raise


# ---------------------------------------------------------------------------
# _cleanup_logger
# ---------------------------------------------------------------------------


def test_cleanup_logger_removes_handler(manager_with_mock_iface, tmp_path):
    """_cleanup_logger removes the file handler and sets it to None."""
    mgr = manager_with_mock_iface
    log_path = tmp_path / "cleanup_test.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    mgr.file_handler = handler
    mgr.file_logger.addHandler(handler)

    mgr._cleanup_logger()

    assert mgr.file_handler is None
    assert handler not in mgr.file_logger.handlers


def test_cleanup_logger_noop_when_no_handler(manager_with_mock_iface):
    """_cleanup_logger is safe to call when file_handler is already None."""
    mgr = manager_with_mock_iface
    mgr.file_handler = None
    # Should not raise
    mgr._cleanup_logger()
