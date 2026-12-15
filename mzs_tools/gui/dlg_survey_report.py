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

import re
import traceback
from datetime import datetime
from pathlib import Path

from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QPixmap
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QGridLayout,
    QHeaderView,
    QLabel,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.db_manager import DatabaseError
from ..core.mzs_project_manager import MzSProjectManager
from ..core.survey_report.reader import SurveyReportError, survey_type_counts
from ..core.survey_report.report import SurveyReportOptions, generate_survey_report, preview_columns
from ..core.survey_report.texts import format_note
from ..plugin_utils.logging import MzSToolsLogger

FORM_CLASS, _ = uic.loadUiType(Path(__file__).parent / f"{Path(__file__).stem}.ui")

DEFAULT_SURVEY_TYPE = "SMS"
PREVIEW_COLUMNS = 3
PREVIEW_CAPTION_HEIGHT = 24
PREVIEW_TAB_INDEX = 1


class DlgSurveyReport(QDialog, FORM_CLASS):
    """Non-modal dialog to create the HTML survey report of the open project and to preview the SMS stratigraphic columns."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setupUi(self)

        self.log = MzSToolsLogger.log
        self.prj_manager = MzSProjectManager.instance()

        # cache key (common scale) of the columns shown in the preview; None = preview to be rebuilt
        self._preview_key: bool | None = None

        self.table_types.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_types.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.file_html.setFilter("HTML (*.html)")

        self.grid_columns = QGridLayout(self.scroll_columns_contents)
        self.grid_columns.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        self.table_types.cellClicked.connect(self._on_type_row_clicked)
        self.cmb_survey_type.currentIndexChanged.connect(self._on_survey_type_changed)
        self.btn_run.clicked.connect(self.run_report)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.btn_refresh_preview.clicked.connect(lambda: self._load_preview(True))
        self.button_box.rejected.connect(self.close)

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)

    def refresh(self):
        """Reload the survey types from the project database; called before each show."""
        previous = self.cmb_survey_type.currentData()

        try:
            counts = survey_type_counts(self.prj_manager.db)
        except (DatabaseError, OSError):
            self.log(traceback.format_exc(), log_level=2)
            counts = []

        self.table_types.setRowCount(len(counts))
        for row, (code, description, count) in enumerate(counts):
            self.table_types.setItem(row, 0, QTableWidgetItem(code))
            self.table_types.setItem(row, 1, QTableWidgetItem(description))
            count_item = QTableWidgetItem(str(count))
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table_types.setItem(row, 2, count_item)

        self.cmb_survey_type.blockSignals(True)
        self.cmb_survey_type.clear()
        for code, description, _count in counts:
            self.cmb_survey_type.addItem(f"{code} - {description}" if description else code, code)
        codes = [code for code, _description, _count in counts]
        if previous in codes:
            self.cmb_survey_type.setCurrentIndex(codes.index(previous))
        elif DEFAULT_SURVEY_TYPE in codes:
            self.cmb_survey_type.setCurrentIndex(codes.index(DEFAULT_SURVEY_TYPE))
        self.cmb_survey_type.blockSignals(False)

        if counts:
            n_surveys = sum(count for _code, _description, count in counts)
            self.lbl_db.setText(self.tr("{0} surveys in {1} types").format(n_surveys, len(counts)))
            self.btn_run.setEnabled(True)
        else:
            self.lbl_db.setText(self.tr("No surveys in the project database"))
            self.btn_run.setEnabled(False)

        attachments_dir = self._attachments_dir()
        if attachments_dir is not None:
            self.file_columns_folder.setFilePath(str(attachments_dir / "colonne_sms"))
        # the directory of the previous report is kept, the file name is rebuilt
        self._on_survey_type_changed()

        self._preview_key = None
        if self.tabs.currentIndex() == PREVIEW_TAB_INDEX:
            self._load_preview(False)

    def _attachments_dir(self) -> Path | None:
        project_path = self.prj_manager.project_path
        return None if project_path is None else project_path / "Allegati"

    def _on_type_row_clicked(self, row: int, _column: int):
        item = self.table_types.item(row, 0)
        if item is None:
            return
        index = self.cmb_survey_type.findData(item.text())
        if index >= 0:
            self.cmb_survey_type.setCurrentIndex(index)

    def _on_survey_type_changed(self, _index: int = -1):
        code = self.cmb_survey_type.currentData()
        is_sms = code == DEFAULT_SURVEY_TYPE
        self.grp_columns.setEnabled(is_sms)
        if not is_sms:
            self.grp_columns.setChecked(False)
        if not code:
            return

        current = self.file_html.filePath().strip()
        if current:
            directory = Path(current).parent
        else:
            attachments_dir = self._attachments_dir()
            if attachments_dir is None:
                return
            directory = attachments_dir
        safe_code = re.sub(r"[^\w.-]", "_", code)
        file_name = f"report_indagini_{safe_code}_{datetime.now().strftime('%Y%m%d')}.html"
        self.file_html.setFilePath(str(directory / file_name))

    def _log_text(self, text: str):
        self.txt_log.appendPlainText(text)

    def run_report(self):
        html_path = self.file_html.filePath().strip()
        if not html_path:
            self._log_text(self.tr("Choose the HTML report file"))
            return

        columns_folder = self.file_columns_folder.filePath().strip()
        options = SurveyReportOptions(
            survey_type=self.cmb_survey_type.currentData(),
            html_path=Path(html_path),
            param_filter=self.txt_param.text().strip() or None,
            common_scale=self.chk_common_scale.isChecked(),
            identical_tolerance=self.spin_identical_tolerance.value(),
            columns_folder=Path(columns_folder) if self.grp_columns.isChecked() and columns_folder else None,
        )

        self.btn_run.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = generate_survey_report(self.prj_manager.db, options)
        except SurveyReportError as e:
            message = format_note(e.note)
            self._log_text(message)
            self.log(message, log_level=1, push=True)
            return
        except (OSError, DatabaseError) as e:
            self._log_text(self.tr("Error: {0}").format(e))
            self.log(traceback.format_exc(), log_level=2)
            self.log(self.tr("Survey report failed: {0}").format(e), log_level=2, push=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
            self.btn_run.setEnabled(True)

        for message in result.messages:
            self._log_text(message)
        summary = self.tr("Done: {0} surveys, {1} charts, {2} stratigraphic columns -> {3}").format(
            result.surveys, result.charts, result.columns, result.html_path
        )
        self._log_text(summary)
        self.log(summary, log_level=3, push=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.html_path)))

    def _on_tab_changed(self, index: int):
        if index == PREVIEW_TAB_INDEX:
            self._load_preview(False)

    def _clear_preview(self):
        while (item := self.grid_columns.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _load_preview(self, force: bool):
        key = self.chk_common_scale.isChecked()
        if not force and self._preview_key == key:
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._clear_preview()
            columns = preview_columns(self.prj_manager.db, key)
            first_size = None
            for k, (zone, survey_id, image) in enumerate(columns):
                pixmap = QPixmap.fromImage(image)
                if first_size is None:
                    first_size = pixmap.size()
                image_label = QLabel()
                image_label.setPixmap(pixmap)
                image_label.setFixedSize(pixmap.size())
                caption = QLabel(self.tr("<b>Tipo_z {0}</b> ({1})").format(zone, survey_id))
                caption.setAlignment(Qt.AlignmentFlag.AlignHCenter)

                cell = QWidget()
                cell_layout = QVBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setSpacing(2)
                cell_layout.addWidget(image_label)
                cell_layout.addWidget(caption)
                cell.setFixedSize(pixmap.width(), pixmap.height() + PREVIEW_CAPTION_HEIGHT)
                self.grid_columns.addWidget(cell, k // PREVIEW_COLUMNS, k % PREVIEW_COLUMNS)

            if first_size is not None:
                n_rows = (len(columns) + PREVIEW_COLUMNS - 1) // PREVIEW_COLUMNS
                self.scroll_columns_contents.setMinimumSize(
                    PREVIEW_COLUMNS * (first_size.width() + 12) + 12,
                    n_rows * (first_size.height() + PREVIEW_CAPTION_HEIGHT + 8) + 12,
                )
            self.lbl_columns.setText(
                self.tr("{0} stratigraphic columns (one SMS per Tipo_z, ascending Tipo_z)").format(len(columns))
            )
            self._preview_key = key
        except SurveyReportError:
            self.lbl_columns.setText(
                self.tr("No SMS stratigraphic columns (tipo_ind SMS with parameter L) in the database")
            )
            self._preview_key = key
        except (OSError, DatabaseError) as e:
            self.log(traceback.format_exc(), log_level=2)
            self.lbl_columns.setText(self.tr("Preview error: {0}").format(e))
        finally:
            QApplication.restoreOverrideCursor()
