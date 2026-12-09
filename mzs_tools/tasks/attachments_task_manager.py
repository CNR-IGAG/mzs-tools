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
import logging

from qgis.core import Qgis, QgsApplication
from qgis.gui import QgsMessageBarItem
from qgis.PyQt import QtCore
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import (
    QProgressBar,
    QPushButton,
)
from qgis.utils import iface

from ..__about__ import __version__
from ..core.mzs_project_manager import MzSProjectManager
from ..plugin_utils.logging import MzSToolsLogger
from ..plugin_utils.misc import remove_message_bar_item
from ..plugin_utils.qt_compat import get_alignment_flag
from ..plugin_utils.settings import PlgOptionsManager
from .attachments_task import AttachmentsTask


class AttachmentsTaskManager:
    def __init__(self, prepend_ids: bool = True):
        self.iface = iface

        self.prepend_ids = prepend_ids

        self.log = MzSToolsLogger.log

        self.prj_manager = MzSProjectManager.instance()

        self.file_logger: logging.Logger = logging.getLogger("mzs_tools.tasks.attachment_manager")
        if not self.file_logger.hasHandlers():
            handler = MzSToolsLogger()
            self.file_logger.addHandler(handler)

        self.manage_attachments_task = None
        self.progress_item: QgsMessageBarItem | None = None

        self.task_failed = False
        # set when the check ends (task completed, terminated or cancelled)
        self.finished = False

        self.debug = PlgOptionsManager.get_plg_settings().debug_mode

    @property
    def is_running(self) -> bool:
        """True from the submission of the task until it ends or is cancelled."""
        return self.manage_attachments_task is not None and not self.finished

    def start_manage_attachments_task(self):
        # setup file-based logging
        timestamp = QtCore.QDateTime.currentDateTime().toString("yyyy-MM-dd_hh-mm-ss")
        filename = f"attachments_check_{timestamp}.log"
        if self.prj_manager.project_path is not None:
            self.log_file_path = self.prj_manager.project_path / "Allegati" / "log" / filename
        else:
            self.log("There is a problem with the project path! Process not started!", log_level=2)
            return
        self.log_file_path.parent.mkdir(parents=True, exist_ok=True)
        self.file_handler = logging.FileHandler(self.log_file_path, encoding="utf-8")
        self.file_logger.addHandler(self.file_handler)
        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        self.file_handler.setFormatter(formatter)
        self.file_logger.setLevel(logging.DEBUG if self.debug else logging.INFO)
        self.file_logger.info(f"MzS Tools version {__version__} - Attachment management log")
        self.file_logger.info(f"Log file: {self.log_file_path}")
        self.file_logger.info("############### Attachments check started")

        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximum(100)
        self.progress_bar.setAlignment(get_alignment_flag("AlignLeft", "AlignVCenter"))
        progress_msg: QgsMessageBarItem = self.iface.messageBar().createMessage(  # type: ignore[attr-defined]
            "MzS Tools", self.tr("Attachments check in progress...")
        )
        progress_msg.layout().addWidget(self.progress_bar)

        cancel_button = QPushButton()
        cancel_button.setText(self.tr("Cancel"))
        cancel_button.clicked.connect(self.cancel_tasks)
        progress_msg.layout().addWidget(cancel_button)

        self.progress_item = self.iface.messageBar().pushWidget(progress_msg, Qgis.MessageLevel.Info)  # type: ignore[attr-defined]

        # QgsApplication.taskManager().progressChanged.connect(self._on_manage_attachments_task_progress)
        # QgsApplication.taskManager().allTasksFinished.connect(self._on_manage_attachments_task_completed)

        self.manage_attachments_task = AttachmentsTask(prepend_ids=self.prepend_ids)
        self.manage_attachments_task.progressChanged.connect(self._on_manage_attachments_task_progress)
        self.manage_attachments_task.taskCompleted.connect(self._on_task_completed)
        self.manage_attachments_task.taskTerminated.connect(self._on_task_terminated)

        QgsApplication.taskManager().addTask(self.manage_attachments_task)

    def _on_manage_attachments_task_progress(self, progress):
        with contextlib.suppress(Exception):
            self.progress_bar.setValue(int(progress))

    def _on_task_completed(self):
        self.finished = True
        msg = self.tr("Attachment check completed successfully. Check the log for missing files or other problems.")
        self.file_logger.info(f"{'#' * 15} {msg}")

        remove_message_bar_item(self.iface.messageBar(), self.progress_item)  # type: ignore[attr-defined]
        # load log file
        log_text = self.log_file_path.read_text(encoding="utf-8")
        self.iface.messageBar().pushMessage(  # type: ignore[attr-defined]
            "MzS Tools",
            msg,
            log_text if log_text else "...",
            level=Qgis.MessageLevel.Success,
            duration=0,
        )
        self.file_logger.removeHandler(self.file_handler)
        self.file_handler.close()

    def _on_task_terminated(self):
        self.finished = True
        self.task_failed = True
        msg = self.tr("Attachment check terminated. Check the log for details.")
        self.file_logger.info(f"{'#' * 15} {msg}")

        remove_message_bar_item(self.iface.messageBar(), self.progress_item)  # type: ignore[attr-defined]
        # load log file
        log_text = self.log_file_path.read_text(encoding="utf-8")
        self.iface.messageBar().pushMessage(  # type: ignore[attr-defined]
            "MzS Tools",
            msg,
            log_text if log_text else "...",
            level=Qgis.MessageLevel.Critical,
            duration=0,
        )
        self.file_logger.removeHandler(self.file_handler)
        self.file_handler.close()

    def cancel_tasks(self):
        self.finished = True
        self.file_logger.warning(f"{'#' * 15} Attachment check cancelled. Terminating all tasks")
        task = self.manage_attachments_task
        if task is not None:
            with contextlib.suppress(RuntimeError):  # the task may have been already deleted by the task manager
                # disconnected first: the "terminated" message must not replace the "cancelled" one
                for signal, slot in (
                    (task.progressChanged, self._on_manage_attachments_task_progress),
                    (task.taskCompleted, self._on_task_completed),
                    (task.taskTerminated, self._on_task_terminated),
                ):
                    with contextlib.suppress(TypeError):
                        signal.disconnect(slot)
                task.cancel()

        remove_message_bar_item(self.iface.messageBar(), self.progress_item)  # type: ignore[attr-defined]
        self.iface.messageBar().pushMessage(  # type: ignore[attr-defined]
            "MzS Tools", self.tr("Attachment check cancelled!"), level=Qgis.MessageLevel.Warning
        )

        self.file_logger.removeHandler(self.file_handler)
        self.file_handler.close()

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)
