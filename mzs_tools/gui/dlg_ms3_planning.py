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

import html
import json
import traceback
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsCoordinateTransform, QgsGeometry, QgsProject, QgsVectorLayer
from qgis.gui import QgsFileWidget
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication, QLocale, Qt, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QPalette
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QFrame,
    QHeaderView,
    QLabel,
    QListWidgetItem,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core.db_manager import DatabaseError
from ..core.ms3_planning.model import (
    ALGORITHM_DOI,
    AUTO_GPKG_NAME_RE,
    DEFAULT_TYPES_PC1,
    DEFAULT_TYPES_PC2,
    TABLES,
    TOTAL_REFERENCE,
    ZONE_TABLES,
    PlanningArea,
    PlanningError,
    PlanningOutputOptions,
    PlanningParams,
    default_gpkg_name,
    params_from_dict,
    search_radius,
    union_area,
)
from ..core.ms3_planning.project_layers import group_name, load_into_project, remove_gpkg_layers, style_and_save
from ..core.ms3_planning.reader import DbSummary, TypeStats, count_sites_in_area, read_db_summary
from ..core.mzs_project_manager import MzSProjectManager
from ..plugin_utils.logging import MzSToolsLogger
from ..tasks.ms3_planning_task import MS3PlanningTask
from .ms3_planning_figures import CoherenceFigure, DataFlowFigure, FamiliesFigure, GridFigure, OutputFigure

FORM_CLASS, _ = uic.loadUiType(Path(__file__).parent / f"{Path(__file__).stem}.ui")

AREA_NAMES = ("area di studio ms3", "area_di_studio_ms3", "area ms3", "area_ms3")
ZONE_LEVELS = ("l1", "l23")
# cmb_missing_quality index -> quality given to the surveys without attend_mis (None = always excluded)
MISSING_QUALITY = (3, 2, 1, None)
JSON_FILE_NAME = "MS3_parametri.json"
RUN_TAB = 5
TABLE_COL_PC1, TABLE_COL_PC2, TABLE_COL_CODE = 0, 1, 2
ALGORITHM_AUTHORS = "Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E., Ortolano, G., & Catalano, S."
ALGORITHM_TITLE = "Python modules for GIS-based planning of Level 3 Seismic Microzonation investigation campaigns"
MZS_TOOLS_DOI = "https://doi.org/10.5281/zenodo.17202163"


class _Card(QFrame):
    """Number and caption of the content cards of the data tab."""

    def __init__(self, value, label: str, color: str | None = None):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        value_label = QLabel(str(value))
        font = value_label.font()
        font.setPointSize(font.pointSize() + 7)
        font.setBold(True)
        value_label.setFont(font)
        if color:
            value_label.setStyleSheet(f"color:{color};")
        caption = QLabel(label)
        # muted text color derived from the palette, readable with light and dark themes
        text = caption.palette().color(QPalette.ColorRole.WindowText)
        caption.setStyleSheet(f"color:rgba({text.red()},{text.green()},{text.blue()},170);")
        layout.addWidget(value_label)
        layout.addWidget(caption)


class DlgMS3Planning(QDialog, FORM_CLASS):
    """Non-modal dialog of the MS3 survey planning (control points) tool."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setupUi(self)

        self.log = MzSToolsLogger.log
        self.prj_manager = MzSProjectManager.instance()

        self.task: MS3PlanningTask | None = None
        self.summary: DbSummary | None = None
        self.area_m2: float | None = None
        self._last_report: Path | None = None
        self._last_gpkg: Path | None = None

        self.fig_data = DataFlowFigure()
        self.fig_grid = GridFigure()
        self.fig_families = FamiliesFigure()
        self.fig_coherence = CoherenceFigure()
        self.fig_output = OutputFigure()
        self.hl_data.addWidget(self.fig_data, 0)
        self.hl_pc.addWidget(self.fig_grid, 0)
        self.hl_types.addWidget(self.fig_families, 0)
        self.hl_criteria.addWidget(self.fig_coherence, 0)
        self.hl_output.addWidget(self.fig_output, 0)

        self.cmb_area.setFilters(Qgis.LayerFilter.PolygonLayer)
        self.cmb_area.setAllowEmptyLayer(True)
        # no implicit first layer: refresh() selects a study area layer by name, otherwise the user chooses
        self.cmb_area.setLayer(None)

        header = self.table_types.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table_types.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self.file_gpkg.setStorageMode(QgsFileWidget.StorageMode.SaveFile)
        self.file_gpkg.setFilter("GeoPackage (*.gpkg)")
        descriptions = self._table_descriptions()
        for name in TABLES:
            item = QListWidgetItem(f"{name} – {descriptions[name]}")
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.list_tables.addItem(item)

        self.txt_info.setHtml(self._info_html())

        self.cmb_area.layerChanged.connect(self._area_changed)
        self.btn_area_file.clicked.connect(self._open_area_file)
        self.cmb_zone_level.currentIndexChanged.connect(self._zone_level_changed)
        for spin in (self.spin_cell1, self.spin_cell2, self.spin_tolerance):
            spin.valueChanged.connect(self._update_figures)
        for check in (self.chk_pc_instab, self.chk_type3, self.chk_filter_quality, self.chk_surveys_instab):
            check.toggled.connect(self._update_figures)
        for radio in (self.rb_diagonal, self.rb_half_side):
            radio.toggled.connect(self._update_figures)
        for combo in (self.cmb_min_quality, self.cmb_missing_quality, self.cmb_reference_type):
            combo.currentIndexChanged.connect(self._update_figures)
        self.table_types.itemChanged.connect(self._update_figures)
        self.chk_all_standard_types.toggled.connect(lambda _checked: self._fill_types(keep=True))
        self.btn_default_types.clicked.connect(lambda: self._set_checked(DEFAULT_TYPES_PC1, DEFAULT_TYPES_PC2))
        self.btn_load_params.clicked.connect(self._load_params)
        self.btn_save_params.clicked.connect(self._save_params)
        self.btn_reset_params.clicked.connect(self._reset_params)
        self.btn_run.clicked.connect(self.run_planning_task)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_open_report.clicked.connect(lambda: self._open_path(self._last_report))
        self.btn_open_folder.clicked.connect(
            lambda: self._open_path(None if self._last_gpkg is None else self._last_gpkg.parent)
        )
        self.button_box.rejected.connect(self.close)

        self.btn_stop.setEnabled(False)
        self.btn_open_report.setEnabled(False)
        self.btn_open_folder.setEnabled(False)
        self._update_figures()

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)

    def _table_descriptions(self) -> dict[str, str]:
        return {
            "indagini_puntuali_complete": self.tr("Complete point surveys (module 1)"),
            "indagini_lineari_complete": self.tr("Complete line surveys (module 1)"),
            "pc_tipo1": self.tr("Type 1 + type 3 PCs (module 2)"),
            "pc_tipo2": self.tr("Type 2 + type 3 PCs (module 2)"),
            "pc_associati_tipo1": self.tr("Type 1 PCs with associated surveys (module 3)"),
            "pc_associati_tipo2": self.tr("Type 2 PCs with associated surveys (module 3)"),
            "report_mops": self.tr("Report per MOPS – table (module 4)"),
            "report_instab": self.tr("Report per unstable zone – table (module 4)"),
            "zone_stabili_report": self.tr("Stable zones with counts (module 4)"),
            "zone_instabili_report": self.tr("Unstable zones with counts (module 4)"),
        }

    def _info_html(self) -> str:
        # tr() calls stay outside the f-strings: pylupdate5 does not extract them from f-strings
        title = self.tr("MS3 survey planning")
        intro = self.tr(
            "GIS planning of the investigation campaigns for Level 3 Seismic Microzonation with the Control Point approach, starting from the indagini.sqlite survey database of MzS Tools."
        )
        algorithms = self.tr("Algorithms")
        workflow = self.tr("The tool implements the workflow in four modules described in:")
        authors = self.tr(
            "Authors of the algorithms: Attilio Porchia, Giuseppe Tortorici, Alberto D’Agostino, Edoardo Peronace, Gaetano Ortolano, Stefano Catalano – University of Catania (DBGES) and CNR-IGAG."
        )
        cite = self.tr("If you use the results, please cite the publication above.")
        integration = self.tr("Integration in MzS Tools")
        credits_text = self.tr("Integrated in MzS Tools by G. Cosentino and F. Pennica.")
        references = self.tr("References")
        return (
            f"<h2>{title}</h2>"
            f"<p>{intro}</p>"
            f"<h3>{algorithms}</h3>"
            f"<p>{workflow}</p>"
            f"<p style='margin-left:16px'>{ALGORITHM_AUTHORS} (2026). <i>{ALGORITHM_TITLE}</i> (Version 1.0.0). Zenodo.<br>"
            f"<a href='{ALGORITHM_DOI}'>{ALGORITHM_DOI}</a></p>"
            f"<p>{authors}</p>"
            f"<p><b>{cite}</b></p>"
            f"<h3>{integration}</h3>"
            f"<p>{credits_text}</p>"
            f"<h3>{references}</h3>"
            f"<p>Cosentino, G., Pennica, F., &amp; Tarquini, E. (2025). MzS Tools. <a href='{MZS_TOOLS_DOI}'>{MZS_TOOLS_DOI}</a><br>"
            "Commissione Tecnica per la Microzonazione Sismica (2020). Standard di rappresentazione e archiviazione "
            "informatica, v4.2.</p>"
        )

    # refresh -------------------------------------------------------------------

    def refresh(self):
        """Reload the project database summary; called before each show."""
        try:
            self.summary = read_db_summary(self.prj_manager.db)
        except (DatabaseError, PlanningError, OSError):
            self.log(traceback.format_exc(), log_level=2)
            self.summary = None

        if self.summary is None:
            self.lbl_db_info.setText(self.tr("The project database cannot be read"))
            self._clear_cards()
            self.lbl_warnings.clear()
            self.lbl_warnings.setStyleSheet("")
            self.table_types.setRowCount(0)
        else:
            summary = self.summary
            crs = summary.crs
            crs_label = f"{crs.authid()} – {crs.description()}" if crs.isValid() else self.tr("n.a.")
            self.lbl_db_info.setText(
                self.tr(
                    "<b>Municipality:</b> {0} &nbsp;·&nbsp; <b>MzS Tools:</b> v{1} &nbsp;·&nbsp; <b>CRS:</b> {2}"
                ).format(
                    html.escape(", ".join(summary.comuni) or self.tr("n.a.")),
                    html.escape(summary.db_version),
                    crs_label,
                )
            )
            self._fill_content()
            self._fill_types(keep=True)
            self._fill_missing_quality_warning()

        if self.cmb_area.currentLayer() is None:
            for layer in QgsProject.instance().mapLayers().values():
                if layer.name().strip().lower() in AREA_NAMES:
                    self.cmb_area.setLayer(layer)
                    if self.cmb_area.currentLayer() is not None:
                        break
        self._update_default_gpkg()
        self._area_changed()
        self.btn_run.setEnabled(self.summary is not None and self.task is None)

    def _zone_tables(self) -> tuple[str, str]:
        return ZONE_TABLES[ZONE_LEVELS[self.cmb_zone_level.currentIndex()]]

    def _clear_cards(self):
        while self.grid_cards.count():
            item = self.grid_cards.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def _zone_level_changed(self, _index: int = -1):
        self._fill_content()

    def _fill_content(self):
        """Fill the content cards and the warnings of the data tab."""
        self._clear_cards()
        summary = self.summary
        if summary is None:
            return
        stab_table, instab_table = self._zone_tables()
        n_stab, types_stab = summary.zones.get(stab_table, (0, 0))
        n_instab, types_instab = summary.zones.get(instab_table, (0, 0))
        cards = (
            (summary.n_point_sites, self.tr("point sites"), None),
            (summary.n_point_surveys, self.tr("point surveys"), None),
            (n_stab, self.tr("stable zones ({0}) · {1} types").format(stab_table, types_stab), "#27AE60"),
            (summary.n_line_sites, self.tr("line sites"), None),
            (summary.n_line_surveys, self.tr("line surveys"), None),
            (n_instab, self.tr("unstable zones ({0}) · {1} types").format(instab_table, types_instab), "#E67E22"),
        )
        for i, (value, label, color) in enumerate(cards):
            self.grid_cards.addWidget(_Card(value, label, color), i // 3, i % 3)

        warnings = list(summary.warnings)
        if n_instab == 0:
            warnings.append(
                self.tr("No unstable zones in {0}: the options about unstable zones will have no effect.").format(
                    instab_table
                )
            )
        self.lbl_warnings.setText("".join(f"<p style='margin:2px'>⚠ {html.escape(w)}</p>" for w in warnings))
        self.lbl_warnings.setStyleSheet(
            "background:#fff6e5; border:1px solid #f0c36d; padding:6px;" if warnings else ""
        )

    def _fill_missing_quality_warning(self):
        summary = self.summary
        n_missing = summary.n_missing_quality if summary else 0
        if n_missing:
            total = summary.n_point_surveys + summary.n_line_surveys
            self.lbl_missing_quality.setText(
                self.tr(
                    "<span style='color:#b9770e'>⚠ {0} surveys out of {1} have no attend_mis: they are handled as chosen above.</span>"
                ).format(n_missing, total)
            )
        else:
            self.lbl_missing_quality.setText(self.tr("attend_mis is filled in for all the surveys."))

    # study area ----------------------------------------------------------------

    def _area_transform(self, layer: QgsVectorLayer) -> QgsCoordinateTransform | None:
        crs_db = self.summary.crs if self.summary else None
        if crs_db is None or not crs_db.isValid() or layer.crs() == crs_db:
            return None
        return QgsCoordinateTransform(layer.crs(), crs_db, QgsProject.instance().transformContext())

    def _area_geometry(self, layer: QgsVectorLayer) -> tuple[QgsGeometry, int]:
        """Return the union of the polygons of the layer in the database CRS and their number; raise PlanningError."""
        geometries = [f.geometry() for f in layer.getFeatures() if f.hasGeometry()]
        return union_area(geometries, self._area_transform(layer)), len(geometries)

    def _open_area_file(self):
        path, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr("MS3 study area"),
            "",
            self.tr("Vector files (*.gpkg *.shp *.geojson *.sqlite *.kml);;All files (*)"),
        )
        if not path:
            return
        layer = QgsVectorLayer(path, "Area di studio MS3", "ogr")
        if not layer.isValid():
            self.log(self.tr("The file cannot be opened as a vector layer: {0}").format(path), log_level=1, push=True)
            return
        QgsProject.instance().addMapLayer(layer)
        self.cmb_area.setLayer(layer)

    def _area_changed(self, _layer=None):
        layer = self.cmb_area.currentLayer()
        self.area_m2 = None
        if layer is None:
            self.lbl_area.setText(
                "<span style='color:#b9770e'>"
                + self.tr("⚠ choose the polygon layer of the MS3 study area")
                + "</span>"
            )
            self._update_figures()
            return
        try:
            geometry, n_polygons = self._area_geometry(layer)
        except PlanningError as e:
            self.lbl_area.setText(f"<span style='color:#b9770e'>⚠ {html.escape(str(e))}</span>")
            self._update_figures()
            return
        self.area_m2 = geometry.area()
        text = self.tr("{0} km² · {1} polygons · {2}").format(
            QLocale().toString(self.area_m2 / 1e6, "f", 2), n_polygons, layer.crs().authid()
        )
        if self.summary is not None:
            try:
                n_point, n_line = count_sites_in_area(self.prj_manager.db, geometry)
            except DatabaseError:
                self.log(traceback.format_exc(), log_level=2)
            else:
                text += "<br>" + self.tr(
                    "inside the area: <b>{0}</b> point sites out of {1}, <b>{2}</b> line sites out of {3}"
                ).format(n_point, self.summary.n_point_sites, n_line, self.summary.n_line_sites)
        self.lbl_area.setText(text)
        self._update_figures()

    # survey types --------------------------------------------------------------

    def _fill_types(self, keep: bool = False):
        summary = self.summary
        types: list[TypeStats] = list(summary.types) if summary else []
        if keep and self.table_types.rowCount() > 0:
            pc1, pc2 = set(self._checked_types(TABLE_COL_PC1)), set(self._checked_types(TABLE_COL_PC2))
        else:
            pc1, pc2 = set(DEFAULT_TYPES_PC1), set(DEFAULT_TYPES_PC2)
        if summary and self.chk_all_standard_types.isChecked():
            present = {t.code for t in types}
            types += [t for t in summary.standard_types if t.code not in present]

        self.table_types.blockSignals(True)
        self.table_types.setRowCount(len(types))
        for row, stats in enumerate(types):
            for col, selected in ((TABLE_COL_PC1, pc1), (TABLE_COL_PC2, pc2)):
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                item.setCheckState(Qt.CheckState.Checked if stats.code in selected else Qt.CheckState.Unchecked)
                self.table_types.setItem(row, col, item)
            values = (stats.code, stats.description, stats.family, stats.n, stats.q1, stats.q2 + stats.q3, stats.qnd)
            for col, value in enumerate(values, start=TABLE_COL_CODE):
                item = QTableWidgetItem(str(value))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                if col >= 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 8 and stats.qnd:
                    item.setBackground(QColor("#fdebd0"))
                    # dark text on the light highlight, also with dark themes
                    item.setForeground(QColor("#5d4037"))
                if col == TABLE_COL_CODE:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table_types.setItem(row, col, item)
        self.table_types.blockSignals(False)
        self._update_figures()

    def _set_checked(self, pc1, pc2):
        self.table_types.blockSignals(True)
        for row in range(self.table_types.rowCount()):
            code = self.table_types.item(row, TABLE_COL_CODE).text()
            for col, selected in ((TABLE_COL_PC1, pc1), (TABLE_COL_PC2, pc2)):
                self.table_types.item(row, col).setCheckState(
                    Qt.CheckState.Checked if code in selected else Qt.CheckState.Unchecked
                )
        self.table_types.blockSignals(False)
        self._update_figures()

    def _checked_types(self, col: int) -> list[str]:
        codes = []
        for row in range(self.table_types.rowCount()):
            item = self.table_types.item(row, col)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                codes.append(self.table_types.item(row, TABLE_COL_CODE).text())
        return codes

    # figures and derived labels ------------------------------------------------

    def _update_reference_types(self):
        """Rebuild the reference type combo: the checked types and the total."""
        codes = sorted(set(self._checked_types(TABLE_COL_PC1)) | set(self._checked_types(TABLE_COL_PC2)))
        items = [*codes, TOTAL_REFERENCE] if codes else []
        current = self.cmb_reference_type.currentData()
        if [self.cmb_reference_type.itemData(i) for i in range(self.cmb_reference_type.count())] == items:
            return
        self.cmb_reference_type.blockSignals(True)
        self.cmb_reference_type.clear()
        for code in items:
            self.cmb_reference_type.addItem(self.tr("total (nTOT)") if code == TOTAL_REFERENCE else code, code)
        index = self.cmb_reference_type.findData(current)
        if index < 0:
            index = self.cmb_reference_type.findData("S")
        self.cmb_reference_type.setCurrentIndex(max(index, 0))
        self.cmb_reference_type.blockSignals(False)

    def _update_figures(self, *_args):
        if not hasattr(self, "fig_output"):
            return
        cell1, cell2 = self.spin_cell1.value(), self.spin_cell2.value()
        diagonal, tolerance = self.rb_diagonal.isChecked(), self.spin_tolerance.value()
        self.fig_grid.set_params(
            cell1=cell1,
            cell2=cell2,
            diag=diagonal,
            tol=tolerance,
            include_instab=self.chk_pc_instab.isChecked(),
            tipo3=self.chk_type3.isChecked(),
        )
        self.lbl_radius.setText(
            self.tr("Type 1 PC: <b>{0} m</b> &nbsp;·&nbsp; Type 2 PC: <b>{1} m</b>").format(
                f"{search_radius(cell1, diagonal, tolerance):.0f}", f"{search_radius(cell2, diagonal, tolerance):.0f}"
            )
        )
        if self.area_m2:
            self.lbl_pc_estimate.setText(
                self.tr("≈ {0} type 1 · ≈ {1} type 2").format(
                    f"{self.area_m2 / cell1**2:.0f}", f"{self.area_m2 / cell2**2:.0f}"
                )
            )
        else:
            self.lbl_pc_estimate.setText(self.tr("– (choose the study area in tab 1)"))

        self._update_reference_types()
        if self.table_types.rowCount():
            counts = {t.code: t.n for t in (self.summary.types if self.summary else [])}
            self.fig_families.set_types(self._checked_types(TABLE_COL_PC1), self._checked_types(TABLE_COL_PC2), counts)
        self.fig_coherence.set_params(
            filter_q=self.chk_filter_quality.isChecked(),
            min_q=self.cmb_min_quality.currentIndex() + 1,
            qnd=MISSING_QUALITY[self.cmb_missing_quality.currentIndex()] or 9,
            ind_instab=self.chk_surveys_instab.isChecked(),
        )
        reference = self.cmb_reference_type.currentData()
        self.fig_output.set_ref("TOT" if reference == TOTAL_REFERENCE else (reference or "S"))

    # output --------------------------------------------------------------------

    def _update_default_gpkg(self):
        """Propose a new time-stamped GeoPackage name unless the user chose a file name."""
        current = self.file_gpkg.filePath().strip()
        if current and not AUTO_GPKG_NAME_RE.match(Path(current).name):
            return
        folder = Path(current).parent if current else self.prj_manager.project_path
        if folder is None:
            return
        # a run completed within the same second must not be overwritten by the next one
        now = datetime.now()
        path = folder / default_gpkg_name(now)
        while path.exists():
            now += timedelta(seconds=1)
            path = folder / default_gpkg_name(now)
        self.file_gpkg.setFilePath(str(path))

    def _checked_tables(self) -> tuple[str, ...]:
        return tuple(
            self.list_tables.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.list_tables.count())
            if self.list_tables.item(i).checkState() == Qt.CheckState.Checked
        )

    # parameters ----------------------------------------------------------------

    def _params(self) -> PlanningParams:
        return PlanningParams(
            zone_level=ZONE_LEVELS[self.cmb_zone_level.currentIndex()],
            cell1=self.spin_cell1.value(),
            cell2=self.spin_cell2.value(),
            pc_in_instab=self.chk_pc_instab.isChecked(),
            add_type3=self.chk_type3.isChecked(),
            types_pc1=tuple(self._checked_types(TABLE_COL_PC1)),
            types_pc2=tuple(self._checked_types(TABLE_COL_PC2)),
            filter_quality=self.chk_filter_quality.isChecked(),
            min_quality=self.cmb_min_quality.currentIndex() + 1,
            missing_quality=MISSING_QUALITY[self.cmb_missing_quality.currentIndex()],
            use_diagonal=self.rb_diagonal.isChecked(),
            tolerance=self.spin_tolerance.value(),
            surveys_in_instab=self.chk_surveys_instab.isChecked(),
            reference_type=self.cmb_reference_type.currentData() or PlanningParams().reference_type,
        )

    def _config(self) -> dict:
        layer = self.cmb_area.currentLayer()
        config = asdict(self._params())
        config.update(
            area_layer_id=layer.id() if layer else "",
            tables=list(self._checked_tables()),
            save_styles=self.chk_save_styles.isChecked(),
            csv=self.chk_csv.isChecked(),
            load=self.chk_load.isChecked(),
            report=self.chk_report.isChecked(),
            open_report=self.chk_open_report.isChecked(),
        )
        return config

    @staticmethod
    def _default_config() -> dict:
        """Default parameters and output options; no area layer and no GeoPackage path."""
        config = asdict(PlanningParams())
        config.update(tables=list(TABLES), save_styles=True, csv=False, load=True, report=True, open_report=True)
        return config

    def _apply_config(self, config: dict):
        if not isinstance(config, dict):
            raise TypeError(self.tr("the file does not hold a parameter dictionary"))
        params = params_from_dict(config)
        self.cmb_zone_level.setCurrentIndex(
            ZONE_LEVELS.index(params.zone_level) if params.zone_level in ZONE_LEVELS else 0
        )
        self.spin_cell1.setValue(params.cell1)
        self.spin_cell2.setValue(params.cell2)
        self.chk_pc_instab.setChecked(params.pc_in_instab)
        self.chk_type3.setChecked(params.add_type3)
        self._set_checked(set(params.types_pc1), set(params.types_pc2))
        self.chk_filter_quality.setChecked(params.filter_quality)
        self.cmb_min_quality.setCurrentIndex(min(max(int(params.min_quality), 1), 3) - 1)
        missing = MISSING_QUALITY.index(params.missing_quality) if params.missing_quality in MISSING_QUALITY else 0
        self.cmb_missing_quality.setCurrentIndex(missing)
        (self.rb_diagonal if params.use_diagonal else self.rb_half_side).setChecked(True)
        self.spin_tolerance.setValue(params.tolerance)
        self.chk_surveys_instab.setChecked(params.surveys_in_instab)
        index = self.cmb_reference_type.findData(params.reference_type)
        if index >= 0:
            self.cmb_reference_type.setCurrentIndex(index)

        tables = config.get("tables")
        for i in range(self.list_tables.count()):
            item = self.list_tables.item(i)
            selected = tables is None or item.data(Qt.ItemDataRole.UserRole) in tables
            item.setCheckState(Qt.CheckState.Checked if selected else Qt.CheckState.Unchecked)
        self.chk_save_styles.setChecked(bool(config.get("save_styles", True)))
        self.chk_csv.setChecked(bool(config.get("csv", False)))
        self.chk_load.setChecked(bool(config.get("load", True)))
        self.chk_report.setChecked(bool(config.get("report", True)))
        self.chk_open_report.setChecked(bool(config.get("open_report", True)))

        layer_id = config.get("area_layer_id")
        layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
        if layer is not None:
            self.cmb_area.setLayer(layer)
        self._update_figures()

    def _json_error(self, message: str):
        self.tabs.setCurrentIndex(RUN_TAB)
        self._append_log(message, 1)

    def _save_params(self):
        start = self.prj_manager.project_path
        path, _filter = QFileDialog.getSaveFileName(
            self,
            self.tr("Save parameters"),
            str((start or Path()) / JSON_FILE_NAME),
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self._config(), indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            self._json_error(self.tr("Cannot save the parameters: {0}").format(e))

    def _load_params(self):
        start = self.prj_manager.project_path
        path, _filter = QFileDialog.getOpenFileName(
            self, self.tr("Load parameters"), str(start) if start else "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            self._apply_config(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            self._json_error(self.tr("Cannot load the parameters: {0}").format(e))

    def _reset_params(self):
        self._apply_config(self._default_config())

    # run -----------------------------------------------------------------------

    def _append_log(self, message: str, level: int = 0):
        if level == 1:
            self.txt_log.appendHtml(f"<span style='color:#b9770e'>⚠ {html.escape(message)}</span>")
        elif level == 2:
            self.txt_log.appendHtml(f"<span style='color:#c0392b'>✖ {html.escape(message)}</span>")
        elif level == 3:
            self.txt_log.appendHtml(f"<span style='color:#1e8449'>{html.escape(message)}</span>")
        else:
            self.txt_log.appendPlainText(message)

    def _fail_validation(self, messages: list[str]):
        self.tabs.setCurrentIndex(RUN_TAB)
        for message in messages:
            self._append_log(message, 1)
            self.log(message, log_level=1, push=True)

    def _set_running(self, running: bool):
        for tab in (self.tab_data, self.tab_pc, self.tab_types, self.tab_criteria, self.tab_output):
            tab.setEnabled(not running)
        for button in (self.btn_load_params, self.btn_save_params, self.btn_reset_params):
            button.setEnabled(not running)
        self.btn_run.setEnabled(not running and self.summary is not None)
        self.btn_stop.setEnabled(running)
        if running:
            self.tabs.setCurrentIndex(RUN_TAB)
            self.txt_log.clear()
            self.progress_bar.setValue(0)
            self.btn_open_report.setEnabled(False)
            self.btn_open_folder.setEnabled(False)

    def _stop(self):
        if self.task is not None:
            self._append_log(self.tr("Stop requested…"))
            self.task.cancel()

    def run_planning_task(self):
        if self.task is not None:
            return
        layer = self.cmb_area.currentLayer()
        params = self._params()
        tables = self._checked_tables()
        gpkg_text = self.file_gpkg.filePath().strip()

        errors = []
        if layer is None or layer.featureCount() == 0:
            errors.append(self.tr("Choose a polygon layer with the MS3 study area"))
        if not params.types_pc1 and not params.types_pc2:
            errors.append(self.tr("Select at least one survey type"))
        if not gpkg_text:
            errors.append(self.tr("Choose the output GeoPackage"))
        if not tables:
            errors.append(self.tr("Select at least one table to write"))
        if errors:
            self._fail_validation(errors)
            return

        try:
            geometry, _n_polygons = self._area_geometry(layer)
        except PlanningError as e:
            self._fail_validation([str(e)])
            return

        gpkg = Path(gpkg_text)
        if gpkg.suffix.lower() != ".gpkg":
            gpkg = gpkg.with_name(gpkg.name + ".gpkg")
            self.file_gpkg.setFilePath(str(gpkg))
        if gpkg.exists():
            remove_gpkg_layers(QgsProject.instance(), gpkg)

        output = PlanningOutputOptions(
            gpkg_path=gpkg, tables=tables, csv=self.chk_csv.isChecked(), html_report=self.chk_report.isChecked()
        )
        task = MS3PlanningTask(
            self.prj_manager.db_path, PlanningArea(geometry, layer.name(), layer.source()), params, output
        )
        task.message.connect(self._append_log)
        task.progressChanged.connect(lambda progress: self.progress_bar.setValue(int(progress)))
        task.taskCompleted.connect(self._on_task_completed)
        task.taskTerminated.connect(self._on_task_terminated)
        self.task = task

        self._set_running(True)
        QgsApplication.taskManager().addTask(task)

    def _on_task_completed(self):
        task = self.task
        try:
            result = task.result
            layers = style_and_save(
                result.gpkg_path,
                result.tables_written,
                result.types,
                result.style_field,
                self.chk_save_styles.isChecked(),
            )
            if self.chk_load.isChecked():
                load_into_project(layers, group_name(result.input.comuni), self.prj_manager)
            self._last_gpkg = result.gpkg_path
            self._last_report = result.report_path
            self.btn_open_folder.setEnabled(True)
            self.btn_open_report.setEnabled(result.report_path is not None)
            if result.report_path is not None and self.chk_open_report.isChecked():
                self._open_path(result.report_path)
            message = self.tr("MS3 survey planning completed in {0} s. GeoPackage: {1}").format(
                f"{result.duration_s:.1f}", result.gpkg_path
            )
            self._append_log(message, 3)
            self.log(message, log_level=3, push=True)
            self._update_default_gpkg()
        except Exception as e:
            self.log(traceback.format_exc(), log_level=2)
            message = self.tr("MS3 survey planning failed: {0}").format(e)
            self._append_log(message, 2)
            self.log(message, log_level=2, push=True)
        self._set_running(False)
        self.task = None

    def _on_task_terminated(self):
        task = self.task
        exception = None if task is None else task.exception
        if isinstance(exception, PlanningError):
            self._append_log(str(exception), 1)
            self.log(str(exception), log_level=1, push=True)
        elif exception is not None:
            trace = "".join(traceback.format_exception(exception))
            self._append_log(trace, 2)
            self.log(trace, log_level=2)
            self.log(self.tr("MS3 survey planning failed: {0}").format(exception), log_level=2, push=True)
        else:
            self._append_log(self.tr("Canceled: the GeoPackage may be incomplete"), 1)
        self._set_running(False)
        self.task = None

    @staticmethod
    def _open_path(path: Path | None):
        if path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _cancel_task(self):
        if self.task is not None:
            self.task.cancel()

    def closeEvent(self, event):
        self._cancel_task()
        super().closeEvent(event)

    def reject(self):
        self._cancel_task()
        super().reject()
