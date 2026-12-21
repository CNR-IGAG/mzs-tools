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
import html
import traceback
from collections import defaultdict
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import NamedTuple

from packaging.version import InvalidVersion
from qgis.core import Qgis, QgsApplication, QgsProject, QgsVectorLayer
from qgis.gui import QgisInterface, QgsDockWidget, QgsMessageBar
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..__about__ import __base_version__, __uri_tracker__
from ..core.constants import is_version_older
from ..core.db_manager import DatabaseError
from ..core.mzs_project_manager import MzSProjectManager
from ..plugin_utils.logging import MzSToolsLogger
from .project_dashboard.charts import (
    SERIES_COLORS,
    STATUS_COLORS,
    BarChart,
    BarRow,
    ChartWidget,
    ColumnChart,
    DonutChart,
    KpiTile,
    ProgressRing,
    Slice,
    status_icon,
)
from .project_dashboard.checks import ProjectChecker, category_label, get_check_definitions
from .project_dashboard.geometry_checks import GeometryChecksTask, create_geometry_checks_task
from .project_dashboard.html_report import HtmlReportBuilder
from .project_dashboard.repository import COUNTED_TABLES, ProjectStatsRepository
from .project_dashboard.stats_model import (
    CheckItem,
    CheckResult,
    ProjectStats,
    ZoneArea,
    category_areas,
    compliance_score,
    compute_deliverables,
    histogram_bins,
    instab_base_code,
    severity_counts,
    top_n,
    zone_category,
)

FORM_CLASS, _ = uic.loadUiType(Path(__file__).parent / f"{Path(__file__).stem}.ui")

ROLE_ID = Qt.ItemDataRole.UserRole  # check id (check nodes) or CheckItem (item nodes), column 0
ROLE_STATUS = Qt.ItemDataRole.UserRole + 1  # status of the check (check nodes), column 0
ROLE_CATEGORY = Qt.ItemDataRole.UserRole + 2  # category of the check (category nodes), column 0

MAX_TREE_ITEMS = 200  # items listed under each check
MAX_TOP_ROWS = 10  # rows of the "most frequent" charts, before the "Other" row
# notice box with its own colours, readable in light and dark themes
NOTICE_STYLE = (
    "QLabel { background-color: #fff3cd; color: #5c4400; border: 1px solid #f3c06b; "
    "border-left: 5px solid #f39c12; border-radius: 4px; padding: 6px; }"
)
NOTICE_LINK_COLOR = "#1a5a8a"
CARD_STYLE = "QFrame#dashboardCard { border: 1px solid palette(mid); border-radius: 6px; }"

COLOR_GOOD = "#1a9641"
COLOR_PARTIAL = "#f39c12"
COLOR_BAD = "#d7191c"
COLUMN_COLOR_SURVEYS = "#4e79a7"
COLUMN_COLOR_FA = "#f28e2b"
ZONE_CATEGORY_COLORS = {
    "stable": "#4575b4",
    "amplification": "#fdae61",
    "FR": "#d73027",
    "LQ": "#7b3294",
    "FAC": "#525252",
    "other": "#a6761d",
    "unknown": "#bababa",
}

KPI_KEYS = (
    "sites_p",
    "sites_l",
    "surveys_p",
    "surveys_l",
    "params_p",
    "params_l",
    "hvsr",
    "curve",
    "zones_l1",
    "zones_l23",
    "cgt",
    "attachments",
)
DELIVERABLE_KEYS = ("cdi", "cgt", "mops", "ms23", "metadata", "plots")
COMPLETENESS_KEYS = ("doc_attached", "doc_found", "with_params", "known_date", "depth_range")
SURVEY_CHARTS = ("surveys_by_class", "surveys_by_type", "surveys_by_year", "params_by_type", "completeness")
ZONATION_CHARTS = ("zones_l1_categories", "zones_l1_codes", "zones_l23_categories", "l23_levels", "fa_histogram")
CGT_TABLES = ("geotec", "forme", "elineari", "epuntuali", "geoidr")


def _ratio_color(percent: float) -> str:
    if percent >= 90:
        return COLOR_GOOD
    if percent >= 60:
        return COLOR_PARTIAL
    return COLOR_BAD


class _DeliverableRow(NamedTuple):
    name: str
    done: int
    total: int
    detail: str  # short text right of the bar
    explanation: str  # plain text, one line per kind of missing item; empty when complete
    tooltip: str  # every criterion, one per line


def _hectares(area_m2: float) -> float:
    return area_m2 / 10000.0


class DockProjectDashboard(QgsDockWidget, FORM_CLASS):
    """Dockable dashboard with the statistics, charts, deliverables status and Standard MS 4.2 compliance
    checks of the open MzS project."""

    def __init__(self, iface: QgisInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.log = MzSToolsLogger.log
        self.setupUi(self)

        self.iface = iface
        self.prj_manager = MzSProjectManager.instance()
        self.definitions = get_check_definitions()
        self.repo = ProjectStatsRepository(self.prj_manager)
        self.checker = ProjectChecker(self.prj_manager, self.definitions)

        # message bar
        self.msg_bar = QgsMessageBar(self.dockWidgetContents)
        self.verticalLayout.insertWidget(0, self.msg_bar)

        # toolbar icons
        self.btn_refresh.setIcon(QgsApplication.getThemeIcon("mActionRefresh.svg"))
        geometry_icon = QgsApplication.getThemeIcon("mActionCheckGeometry.svg")
        if geometry_icon.isNull():
            geometry_icon = QgsApplication.getThemeIcon("mIconWarning.svg")
        self.btn_geometry_checks.setIcon(geometry_icon)
        self.btn_geometry_checks.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_export_html.setIcon(QgsApplication.getThemeIcon("mActionFileSave.svg"))
        for button in (self.btn_refresh, self.btn_export_html):
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        # state
        self._active = False
        self._stale = True
        self._stats: ProjectStats | None = None
        self._sql_results: list[CheckResult] = []
        self._geometry_results: list[CheckResult] | None = None
        self._geometry_time: str | None = None
        self._geometry_outdated = False
        self._geometry_task: GeometryChecksTask | None = None
        self._geometry_run_id = 0
        self._layer_connections: list[tuple[QgsVectorLayer, str, object]] = []
        self._tracked_layer_ids: set[str] = set()
        self._project_connected = False

        # delayed reload (external edits)
        self.reload_timer = QTimer(self)
        self.reload_timer.setSingleShot(True)
        self.reload_timer.setInterval(1000)
        self.reload_timer.timeout.connect(self._on_reload_timeout)
        self.visibilityChanged.connect(self._on_visibility_changed)

        # widgets
        self.kpi_tiles: dict[str, KpiTile] = {}
        self.charts: dict[str, ChartWidget] = {}
        self._deliverable_widgets: dict[str, tuple[QProgressBar, QLabel, QLabel]] = {}
        self._card_titles: dict[str, str] = {}
        self._kpi_captions: dict[str, str] = {}
        self._build_overview()
        self._build_surveys()
        self._build_zonation()
        self._build_compliance()

        # buttons
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_geometry_checks.clicked.connect(self.run_geometry_checks)
        self.btn_export_html.clicked.connect(self._on_export_html)

        self.dockWidgetContents.setEnabled(False)

    def tr(self, message: str, disambiguation: str | None = None, n: int = -1) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message, disambiguation, n)

    # ------------------------------------------------------------------ widgets

    def _card(self, layout: QVBoxLayout, title: str) -> QVBoxLayout:
        """Add a framed card with a bold title to the layout and return its inner layout."""
        frame = QFrame()
        frame.setObjectName("dashboardCard")
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        inner = QVBoxLayout(frame)
        title_label = QLabel(title)
        font = title_label.font()
        font.setBold(True)
        title_label.setFont(font)
        inner.addWidget(title_label)
        layout.addWidget(frame)
        return inner

    def _build_overview(self) -> None:
        layout = self.overview_layout
        self.overview_content.setStyleSheet(CARD_STYLE)

        title, feedback, disclaimer = self._notice_texts()
        link = f'<a style="color:{NOTICE_LINK_COLOR}" href="{html.escape(__uri_tracker__)}">GitHub</a>'
        self.notice_label = QLabel(
            f"<b>⚠ {html.escape(title)}</b><br>{html.escape(feedback).format(link)}<br><br>{html.escape(disclaimer)}"
        )
        self.notice_label.setObjectName("dashboardNotice")
        self.notice_label.setTextFormat(Qt.TextFormat.RichText)
        self.notice_label.setWordWrap(True)
        self.notice_label.setOpenExternalLinks(True)
        self.notice_label.setStyleSheet(NOTICE_STYLE)
        layout.addWidget(self.notice_label)

        self.header_label = QLabel()
        self.header_label.setTextFormat(Qt.TextFormat.RichText)
        self.header_label.setWordWrap(True)
        self.header_label.setOpenExternalLinks(False)
        layout.addWidget(self.header_label)

        # compliance
        card = self._card(layout, self.tr("Compliance"))
        row = QHBoxLayout()
        self.score_ring = ProgressRing()
        row.addWidget(self.score_ring)
        self.score_label = QLabel()
        self.score_label.setTextFormat(Qt.TextFormat.RichText)
        self.score_label.setWordWrap(True)
        row.addWidget(self.score_label, 1)
        card.addLayout(row)

        # key figures
        captions = self._kpi_captions = {
            "sites_p": self.tr("Point sites"),
            "sites_l": self.tr("Line sites"),
            "surveys_p": self.tr("Point surveys"),
            "surveys_l": self.tr("Line surveys"),
            "params_p": self.tr("Point parameters"),
            "params_l": self.tr("Line parameters"),
            "hvsr": self.tr("HVSR records"),
            "curve": self.tr("Curve points"),
            "zones_l1": self.tr("Level 1 zones"),
            "zones_l23": self.tr("Level 2/3 zones"),
            "cgt": self.tr("CGT features"),
            "attachments": self.tr("Attached files"),
        }
        card = self._card(layout, self.tr("Key figures"))
        grid = QGridLayout()
        for i, key in enumerate(KPI_KEYS):
            tile = KpiTile(captions[key], SERIES_COLORS[i % len(SERIES_COLORS)])
            self.kpi_tiles[key] = tile
            grid.addWidget(tile, i // 3, i % 3)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        card.addLayout(grid)

        # deliverables
        names = self._deliverable_names()
        card = self._card(layout, self.tr("Deliverables"))
        intro = QLabel(
            self.tr(
                "Each bar counts the criteria met: required data present and related checks passed. "
                "Hover a bar to see all the criteria."
            )
        )
        intro.setWordWrap(True)
        card.addWidget(intro)
        grid = QGridLayout()
        for index, key in enumerate(DELIVERABLE_KEYS):
            bar = QProgressBar()
            bar.setTextVisible(True)
            bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            detail = QLabel("–")
            detail.setWordWrap(True)  # wrapping labels may shrink: long (translated) texts must not widen the dock
            name_label = QLabel(names[key])
            name_label.setWordWrap(True)
            explanation = QLabel()
            explanation.setWordWrap(True)
            explanation.setTextFormat(Qt.TextFormat.RichText)
            explanation.setVisible(False)
            self._deliverable_widgets[key] = (bar, detail, explanation)
            row_index = 2 * index
            grid.addWidget(name_label, row_index, 0)
            grid.addWidget(bar, row_index, 1)
            grid.addWidget(detail, row_index, 2)
            grid.addWidget(explanation, row_index + 1, 0, 1, 3)
        grid.setColumnStretch(1, 1)
        card.addLayout(grid)

        # status
        card = self._card(layout, self.tr("Status"))
        self.status_label = QLabel()
        self.status_label.setTextFormat(Qt.TextFormat.RichText)
        self.status_label.setWordWrap(True)
        card.addWidget(self.status_label)

        # metadata
        card = self._card(layout, self.tr("Study metadata"))
        self.metadata_label = QLabel()
        self.metadata_label.setTextFormat(Qt.TextFormat.RichText)
        self.metadata_label.setWordWrap(True)
        self.metadata_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.addWidget(self.metadata_label)

        layout.addStretch(1)

    def _build_surveys(self) -> None:
        layout = self.surveys_layout
        self.surveys_content.setStyleSheet(CARD_STYLE)
        specs = (
            ("surveys_by_class", BarChart, self.tr("Surveys by class")),
            ("surveys_by_type", BarChart, self.tr("Most frequent survey types")),
            ("surveys_by_year", ColumnChart, self.tr("Surveys by year (n.d. = unknown date)")),
            ("params_by_type", BarChart, self.tr("Most frequent parameters")),
            ("completeness", BarChart, self.tr("Data completeness")),
        )
        self._add_chart_cards(layout, specs)
        layout.addStretch(1)

    def _build_zonation(self) -> None:
        layout = self.zonation_layout
        self.zonation_content.setStyleSheet(CARD_STYLE)
        specs = (
            ("zones_l1_categories", DonutChart, self.tr("Level 1 (MOPS) – area by zone category")),
            ("zones_l1_codes", BarChart, self.tr("Level 1 – area by zone code")),
            ("zones_l23_categories", DonutChart, self.tr("Level 2/3 – area by zone category")),
            ("l23_levels", BarChart, self.tr("Level 2/3 zones by level")),
            ("fa_histogram", ColumnChart, self.tr("Level 2/3 – FA distribution")),
        )
        self._add_chart_cards(layout, specs, after={"zones_l1_categories": self._build_coverage_label})
        layout.addStretch(1)

    def _add_chart_cards(self, layout: QVBoxLayout, specs, after: dict | None = None) -> None:
        for key, chart_class, title in specs:
            card = self._card(layout, title)
            chart = chart_class()
            self.charts[key] = chart
            self._card_titles[key] = title
            card.addWidget(chart)
            if after and key in after:
                after[key](card)

    def _build_coverage_label(self, card: QVBoxLayout) -> None:
        self.coverage_label = QLabel()
        self.coverage_label.setWordWrap(True)
        card.addWidget(self.coverage_label)

    def _build_compliance(self) -> None:
        self.checks_tree.setHeaderLabels([self.tr("Check"), self.tr("Level"), self.tr("Items")])
        self.checks_tree.setColumnWidth(0, 280)
        self.checks_tree.setColumnWidth(1, 45)
        self.checks_tree.itemDoubleClicked.connect(self._locate)
        self.chk_only_failed.toggled.connect(self._apply_check_filter)
        _title, _feedback, disclaimer = self._notice_texts()
        self.compliance_notice_label = QLabel(f"⚠ {disclaimer}")
        self.compliance_notice_label.setWordWrap(True)
        self.compliance_notice_label.setStyleSheet(NOTICE_STYLE)
        self.verticalLayout_tab_compliance.insertWidget(1, self.compliance_notice_label)

    def _notice_texts(self) -> tuple[str, str, str]:
        """Title, feedback request ({} = link to the issue tracker) and disclaimer of the experimental notice."""
        return (
            self.tr("Experimental feature"),
            self.tr(
                "The project dashboard is experimental and may still be incomplete or inaccurate. "
                "Feedback and bug reports are welcome on {}."
            ),
            self.tr(
                "The compliance score and the checks are meant to guide you through the study: they do not "
                "guarantee in any way that the study will pass the official validation checks."
            ),
        )

    # ------------------------------------------------------------------ project / layers

    def on_project_changed(self) -> None:
        """Reconnect to the layers of the new project, or disable the dock when no usable MzS project is open."""
        self._cancel_geometry_task()
        self._disconnect_layers()
        self.msg_bar.clearWidgets()
        self._connect_project_signals()

        self._active = bool(self.prj_manager.is_mzs_project and not self.prj_manager.project_updateable)
        self._geometry_results = None
        self._geometry_time = None
        self._geometry_outdated = False

        if self._active:
            self._connect_layers()
            self.dockWidgetContents.setEnabled(True)
            self._refresh_if_visible()
        else:
            self._deactivate()

    def _deactivate(self) -> None:
        """Stop reloading, empty the widgets and disable the contents until a usable MzS project is opened."""
        self._active = False
        self.reload_timer.stop()
        self._stats = None
        self._sql_results = []
        self.checks_tree.clear()
        for tile in self.kpi_tiles.values():
            tile.set_value("–")
        for chart in self.charts.values():
            if isinstance(chart, DonutChart):
                chart.set_data([], "", "")
            elif isinstance(chart, ColumnChart):
                chart.set_data([], COLUMN_COLOR_SURVEYS)
            elif isinstance(chart, BarChart):
                chart.set_data([])
        self.score_ring.set_value(None, "")
        self.dockWidgetContents.setEnabled(False)

    def _on_project_cleared(self) -> None:
        # the project manager closes its DB connection on clear, and loading the next project may run
        # the event loop (e.g. an authentication dialog) before check_project calls on_project_changed
        self._cancel_geometry_task()
        self._disconnect_layers()
        self._deactivate()

    def cleanup(self) -> None:
        """Disconnect from all signals; called when the plugin is unloaded."""
        self.reload_timer.stop()
        self._cancel_geometry_task()
        self._disconnect_layers()
        if self._project_connected:
            with contextlib.suppress(TypeError, RuntimeError):
                QgsProject.instance().layersWillBeRemoved.disconnect(self._on_layers_will_be_removed)
            with contextlib.suppress(TypeError, RuntimeError):
                QgsProject.instance().cleared.disconnect(self._on_project_cleared)
            self._project_connected = False

    def _connect_project_signals(self) -> None:
        if not self._project_connected:
            QgsProject.instance().layersWillBeRemoved.connect(self._on_layers_will_be_removed)
            QgsProject.instance().cleared.connect(self._on_project_cleared)
            self._project_connected = True

    def _layer(self, table: str) -> QgsVectorLayer | None:
        layer_id = self.prj_manager.find_layer_by_table_name_role(table, "editing")
        layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
        return layer if isinstance(layer, QgsVectorLayer) else None  # type: ignore[return-value]

    def _connect_layers(self) -> None:
        self._disconnect_layers()
        for table in (*COUNTED_TABLES, "metadati"):
            layer = self._layer(table)
            if layer is None:
                continue
            slot = self._on_layer_committed
            layer.afterCommitChanges.connect(slot)
            self._layer_connections.append((layer, "afterCommitChanges", slot))
            self._tracked_layer_ids.add(layer.id())

    def _disconnect_layers(self) -> None:
        for layer, signal_name, slot in self._layer_connections:
            with contextlib.suppress(TypeError, RuntimeError):
                getattr(layer, signal_name).disconnect(slot)
        self._layer_connections.clear()
        self._tracked_layer_ids.clear()

    def _on_layers_will_be_removed(self, layer_ids) -> None:
        if self._tracked_layer_ids.intersection(layer_ids):
            self._disconnect_layers()
            self.reload_timer.start()

    def _on_layer_committed(self) -> None:
        if self._geometry_results is not None:
            self._geometry_outdated = True
        if self.isUserVisible():
            # restarted by every commit: a burst of commits results in a single refresh
            self.reload_timer.start()
        else:
            self._stale = True

    def _on_reload_timeout(self) -> None:
        if not self._active:
            return
        self._connect_layers()
        self._refresh_if_visible()

    def _on_visibility_changed(self, visible: bool) -> None:
        if visible and self._active and self._stale:
            self.refresh()

    def _refresh_if_visible(self) -> None:
        if self.isUserVisible():
            self.refresh()
        else:
            self._stale = True

    def _push(self, level, text: str, duration: int = 6) -> None:
        self.msg_bar.pushMessage(text, level, duration)

    # ------------------------------------------------------------------ refresh

    def refresh(self) -> None:
        """Collect the statistics, run the SQL checks and update every widget."""
        if not self._active:
            return
        if self.reload_timer.isActive():
            # the pending delayed refresh is made redundant by this one, but it also reconnects the layers
            self.reload_timer.stop()
            self._connect_layers()
        try:
            stats = self.repo.collect()
            sql_results = self.checker.run_sql_checks()
        except (DatabaseError, RuntimeError) as exc:
            self.log(traceback.format_exc(), log_level=2)
            self._push(Qgis.MessageLevel.Critical, self.tr("Cannot read project data: {}").format(exc))
            return
        self._stats = stats
        self._sql_results = sql_results
        self._stale = False
        self._populate()

    def _results(self) -> list[CheckResult]:
        geometry = (
            self._geometry_results if self._geometry_results is not None else self.checker.not_run_geometry_results()
        )
        return self._sql_results + geometry

    def _populate(self) -> None:
        stats = self._stats
        if stats is None:
            return
        results = self._results()

        self.title_label.setText(self._title_text(stats))
        self._populate_overview(stats, results)
        self._populate_surveys(stats)
        self._populate_zonation(stats)
        self._populate_compliance(results)

    # -- overview

    def _comuni_names(self, stats: ProjectStats) -> str:
        names = [comune for comune, _provincia, _regione, _istat in stats.comuni]
        return ", ".join(names)

    @staticmethod
    def _comune_html(comune: tuple[str, str, str, str]) -> str:
        name, provincia, regione, istat = (html.escape(value) for value in comune)
        return f"<b>{name}</b> ({provincia}, {regione}) – ISTAT {istat}"

    def _title_text(self, stats: ProjectStats) -> str:
        if not stats.comuni:
            return ""
        if len(stats.comuni) > 1:
            return "<b>{}</b> ({})".format(
                html.escape(self._comuni_names(stats)), self.tr("{} municipalities").format(len(stats.comuni))
            )
        return self._comune_html(stats.comuni[0])

    def _kpi_values(self, stats: ProjectStats) -> dict[str, int]:
        def c(table: str) -> int:
            return stats.table_counts.get(table, 0)

        return {
            "sites_p": c("sito_puntuale"),
            "sites_l": c("sito_lineare"),
            "surveys_p": c("indagini_puntuali"),
            "surveys_l": c("indagini_lineari"),
            "params_p": c("parametri_puntuali"),
            "params_l": c("parametri_lineari"),
            "hvsr": c("hvsr"),
            "curve": c("curve"),
            "zones_l1": c("stab_l1") + c("instab_l1"),
            "zones_l23": c("stab_l23") + c("instab_l23"),
            "cgt": sum(c(table) for table in CGT_TABLES),
            "attachments": stats.attachments,
        }

    def _deliverable_names(self) -> dict[str, str]:
        return {
            "cdi": self.tr("Survey map (CdI)"),
            "cgt": self.tr("Geological-technical map (CGT)"),
            "mops": self.tr("Level 1 map (MOPS)"),
            "ms23": self.tr("Level 2/3 maps (MS)"),
            "metadata": self.tr("Metadata"),
            "plots": self.tr("Exported maps (Allegati/Plot)"),
        }

    def _criterion_labels(self) -> dict[str, str]:
        """Labels of the data criteria of the deliverables (check criteria use the check titles)."""
        return {
            "sites": self.tr("survey sites"),
            "surveys": self.tr("surveys"),
            "params": self.tr("survey parameters"),
            "geotec": self.tr("geological-technical units (Geotec)"),
            "cgt_elements": self.tr("geomorphological forms or geological elements (Forme, Elineari, Epuntuali)"),
            "geoidr": self.tr("hydrogeological elements (Geoidr)"),
            "zones_l1": self.tr("level 1 zones (Stab, Instab)"),
            "zones_l23": self.tr("level 2/3 zones (Stab, Instab)"),
        }

    def _deliverable_rows(self, stats: ProjectStats, results: list[CheckResult]) -> list[_DeliverableRow]:
        """Rows of the deliverables card; ``explanation`` is plain text, one line per kind of missing item."""
        names = self._deliverable_names()
        data_labels = self._criterion_labels()
        by_id = {r.definition.check_id: r for r in results}
        rows = []
        for deliverable in compute_deliverables(stats, results):
            key = deliverable.key
            explanation = ""
            detail = ""
            if key == "metadata":
                detail = self.tr("{} of {} required fields").format(deliverable.done, deliverable.total)
                tooltip = self.tr("Required metadata fields filled (Standard MS 4.2, p.63–64)")
                meta_row, meta_fields = by_id.get("META_ROW"), by_id.get("META_FIELDS")
                if meta_row and meta_row.status == "fail":
                    explanation = self.tr("No metadata record: fill it in with 'Edit project metadata'")
                elif meta_fields and meta_fields.status == "fail":
                    fields = ", ".join(item.label for item in meta_fields.items)
                    explanation = self.tr("Empty required fields: {}").format(fields)
            elif key == "plots":
                detail = self.tr("{} PDF files").format(stats.plot_pdfs)
                maps = [names["cdi"], names["cgt"], names["mops"]] + ([names["ms23"]] if deliverable.total > 3 else [])
                tooltip = self.tr("One PDF per map, exported from the print layouts into Allegati/Plot: {}").format(
                    ", ".join(maps)
                )
                if deliverable.done < deliverable.total:
                    explanation = self.tr("{} of {} expected PDF maps missing in Allegati/Plot").format(
                        deliverable.total - deliverable.done, deliverable.total
                    )
            else:
                explanation, tooltip = self._criteria_texts(deliverable.criteria, by_id, data_labels)
            rows.append(_DeliverableRow(names[key], deliverable.done, deliverable.total, detail, explanation, tooltip))
        return rows

    def _criteria_texts(
        self,
        criteria: tuple[tuple[str, str], ...],
        by_id: dict[str, CheckResult],
        data_labels: dict[str, str],
    ) -> tuple[str, str]:
        """Return the explanation of what is missing and the tooltip listing every criterion."""
        missing_data: list[str] = []
        failed: list[str] = []
        not_run: list[str] = []
        tooltip_lines = []
        for name, state in criteria:
            if name in data_labels:
                label = self.tr("Data: {}").format(data_labels[name])
                titles = [data_labels[name]]
            elif name == "survey_checks":
                label = self.tr("Check: survey error checks")
                titles = [
                    r.definition.title
                    for r in by_id.values()
                    if r.definition.category == "surveys" and r.definition.severity == "error" and r.status == "fail"
                ]
            else:
                result = by_id.get(name)
                title = result.definition.title if result else name
                label = self.tr("Check: {}").format(title)
                titles = [title]
            mark = {"done": "✓", "missing": "✗"}.get(state, "–")
            suffix = self.tr(" (not run)") if state == "not_run" else ""
            tooltip_lines.append(f"{mark} {label}{suffix}")
            if state == "missing":
                (missing_data if name in data_labels else failed).extend(titles)
            elif state == "not_run":
                not_run.extend(titles)

        parts = []
        if missing_data:
            parts.append(self.tr("Missing data: {}").format(", ".join(missing_data)))
        if failed:
            parts.append(self.tr("Failed checks: {}").format("; ".join(failed)))
        if not_run:
            parts.append(self.tr("Not evaluated until the geometric checks are run: {}").format("; ".join(not_run)))
        return "\n".join(parts), "\n".join(tooltip_lines)

    def _severity_texts(self, counts: dict[str, int]) -> dict[str, str]:
        """Counts of the failed checks per severity, as plural-aware texts ("1 error", "3 errors")."""
        return {
            "error": self.tr("%n error(s)", None, counts["error"]),
            "warning": self.tr("%n warning(s)", None, counts["warning"]),
            "info": self.tr("%n notice(s)", None, counts["info"]),
        }

    def _status_rows(self, stats: ProjectStats) -> list[tuple[str, str]]:
        dash = "–"
        return [
            (self.tr("Project version"), stats.project_version or dash),
            (self.tr("Plugin version"), stats.plugin_version or dash),
            (self.tr("Database version"), stats.db_version or dash),
            (self.tr("Last structure update"), stats.last_update or dash),
            (self.tr("Database last modified"), stats.db_modified or dash),
            (self.tr("Project status"), self._project_status_text(stats.project_version) or dash),
        ]

    def _project_status_text(self, project_version: str | None) -> str:
        """Status of the project structure; the dashboard is only active on projects that need no update."""
        if not project_version:
            return ""
        if project_version == __base_version__:
            return self.tr("Up to date")
        with contextlib.suppress(InvalidVersion):
            if is_version_older(__base_version__, project_version):
                return self.tr("Saved with a newer plugin version")
        return ""

    def _metadata_rows(self, stats: ProjectStats) -> list[tuple[str, str]]:
        """Main filled fields of the metadata record, in display order."""
        labels = {
            "desc_dato": self.tr("Description"),
            "id_metadato": self.tr("Metadata ID"),
            "resp_metadato_nome": self.tr("Author"),
            "resp_metadato_email": self.tr("Author email"),
            "data_metadato": self.tr("Metadata date"),
            "proprieta_dato_nome": self.tr("Data owner"),
            "contatto_dato_nome": self.tr("Contact point"),
            "data_dato": self.tr("Data date"),
            "scala": self.tr("Nominal scale"),
            "precisione": self.tr("Accuracy (m)"),
            "srs_dati": self.tr("Reference system (EPSG)"),
            "keywords": self.tr("Keywords"),
            "genealogia": self.tr("Lineage"),
        }
        return [
            (label, f"1:{value}" if name == "scala" else value)
            for name, label in labels.items()
            if (value := stats.metadata.get(name))
        ]

    def _metadata_html(self, stats: ProjectStats) -> str:
        rows = self._metadata_rows(stats)
        if not rows:
            return html.escape(self.tr("No metadata record: fill it in with 'Edit project metadata'"))
        return (
            "<table cellspacing='2'>"
            + "".join(
                f"<tr><td valign='top'><b>{html.escape(label)}</b>&nbsp;&nbsp;</td><td>{html.escape(value)}</td></tr>"
                for label, value in rows
            )
            + "</table>"
        )

    def _populate_overview(self, stats: ProjectStats, results: list[CheckResult]) -> None:
        lines = [self._comune_html(comune) for comune in stats.comuni]
        if self.prj_manager.project_path:
            # zero-width spaces let the label wrap long paths
            path = html.escape(str(self.prj_manager.project_path)).replace("/", "/\u200b")
            lines.append(f"<small>{path}</small>")
        self.header_label.setText("<br>".join(lines))

        score = compliance_score(results)
        counts = severity_counts(results)
        self.score_ring.set_value(score, self.tr("Compliance"))
        parts = [
            f'<span style="color:{STATUS_COLORS[severity]}"><b>{html.escape(text)}</b></span>'
            for severity, text in self._severity_texts(counts).items()
        ]
        self.score_label.setText("<br>".join(parts))

        for key, value in self._kpi_values(stats).items():
            self.kpi_tiles[key].set_value(str(int(value)))

        for (bar, detail, explanation), row in zip(
            self._deliverable_widgets.values(), self._deliverable_rows(stats, results), strict=True
        ):
            done, total = row.done, row.total
            color = COLOR_GOOD if done == total > 0 else COLOR_PARTIAL if done > 0 else COLOR_BAD
            bar.setRange(0, max(total, 1))
            bar.setValue(done)
            bar.setFormat(f"{done}/{total}")
            bar.setStyleSheet(f"QProgressBar::chunk {{ background-color: {color}; }}")
            bar.setToolTip(row.tooltip)
            detail.setText(row.detail)
            text = html.escape(row.explanation).replace("\n", "<br>")
            explanation.setText(f"<small>{text}</small>" if text else "")
            explanation.setVisible(bool(text))

        self.status_label.setText(
            "<table cellspacing='2'>"
            + "".join(
                f"<tr><td><b>{html.escape(label)}</b>&nbsp;&nbsp;</td><td>{html.escape(value)}</td></tr>"
                for label, value in self._status_rows(stats)
            )
            + "</table>"
        )
        self.metadata_label.setText(self._metadata_html(stats))

    # -- surveys

    def _count_rows(self, rows: list[tuple[str, str, int]]) -> list[BarRow]:
        return [
            BarRow(f"{code} – {description}" if code else description, count, str(count))
            for code, description, count in rows
        ]

    def _completeness_labels(self) -> dict[str, str]:
        return {
            "doc_attached": self.tr("Surveys with an attached document"),
            "doc_found": self.tr("Attached documents found"),
            "with_params": self.tr("Surveys with parameters"),
            "known_date": self.tr("Surveys with a known date"),
            "depth_range": self.tr("Point surveys with depth range"),
        }

    def _populate_surveys(self, stats: ProjectStats) -> None:
        other = self.tr("Other")
        self.charts["surveys_by_class"].set_data(self._count_rows(stats.surveys_by_class))  # type: ignore[attr-defined]
        self.charts["surveys_by_type"].set_data(  # type: ignore[attr-defined]
            self._count_rows(top_n(stats.surveys_by_type, MAX_TOP_ROWS, other))
        )
        self.charts["surveys_by_year"].set_data(  # type: ignore[attr-defined]
            [(year, float(count)) for year, count in stats.surveys_by_year], COLUMN_COLOR_SURVEYS
        )
        self.charts["params_by_type"].set_data(  # type: ignore[attr-defined]
            self._count_rows(top_n(stats.params_by_type, MAX_TOP_ROWS, other))
        )

        labels = self._completeness_labels()
        completeness = {key: (num, den) for key, num, den in stats.completeness}
        rows = []
        for key in COMPLETENESS_KEYS:
            if key not in completeness:
                continue
            num, den = completeness[key]
            pct = 100.0 * num / den if den else 0.0
            rows.append(BarRow(labels[key], pct, f"{pct:.0f}% ({num}/{den})", _ratio_color(pct)))
        self.charts["completeness"].set_data(rows, max_value=100)  # type: ignore[attr-defined]

    # -- zonation

    def _category_labels(self) -> dict[str, str]:
        return {
            "stable": self.tr("Stable zones"),
            "amplification": self.tr("Amplification zones"),
            "FR": self.tr("Slope instability"),
            "LQ": self.tr("Liquefaction"),
            "FAC": self.tr("Active and capable faults"),
            "other": self.tr("Other instabilities"),
            "unknown": self.tr("Unknown code"),
        }

    def _category_slices(self, zones: list[ZoneArea]) -> tuple[list[Slice], float]:
        labels = self._category_labels()
        slices = [
            Slice(labels[category], _hectares(area), ZONE_CATEGORY_COLORS[category], f"{_hectares(area):.1f} ha")
            for category, area in category_areas(zones)
        ]
        return slices, sum(s.value for s in slices)

    @staticmethod
    def _zone_code_label(zone: ZoneArea) -> str:
        if zone.code is None:
            return "?"
        if zone.table.startswith("instab") and zone.code >= 10000:
            return f"{instab_base_code(zone.code)}-{zone.code % 10000}"
        return str(zone.code)

    def _populate_zonation(self, stats: ProjectStats) -> None:
        slices, total_ha = self._category_slices(stats.zones_l1)
        self.charts["zones_l1_categories"].set_data(slices, f"{total_ha:.0f}", "ha")  # type: ignore[attr-defined]
        if stats.comune_area > 0:
            coverage = self.tr("Level 1 zones cover {:.1f} ha ({:.1f}% of the municipality area)").format(
                total_ha, 100.0 * total_ha / _hectares(stats.comune_area)
            )
        else:
            coverage = self.tr("Level 1 zones cover {:.1f} ha").format(total_ha)
        self.coverage_label.setText(coverage)

        code_rows = [
            BarRow(
                self._zone_code_label(zone),
                _hectares(zone.area),
                f"{_hectares(zone.area):.1f} ha ({zone.count})",
                ZONE_CATEGORY_COLORS[zone_category(zone.table, zone.code)],
            )
            for zone in sorted(stats.zones_l1, key=lambda z: z.area, reverse=True)
        ]
        self.charts["zones_l1_codes"].set_data(code_rows)  # type: ignore[attr-defined]

        slices, total_ha = self._category_slices(stats.zones_l23)
        self.charts["zones_l23_categories"].set_data(slices, f"{total_ha:.0f}", "ha")  # type: ignore[attr-defined]

        levels = sorted(stats.l23_levels.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))
        level_rows = [
            BarRow(self.tr("Level not set") if level is None else self.tr("Level {}").format(level), n, str(n))
            for level, n in levels
        ]
        self.charts["l23_levels"].set_data(level_rows)  # type: ignore[attr-defined]

        self.charts["fa_histogram"].set_data(  # type: ignore[attr-defined]
            [(label, float(n)) for label, n in histogram_bins(stats.fa_values)], COLUMN_COLOR_FA
        )

    # -- compliance

    def _geometry_status_text(self) -> str:
        if self._geometry_results is None:
            return self.tr("Geometric checks not run yet: press 'Geometric checks'.")
        text = self.tr("Geometric checks run at {}.").format(self._geometry_time or "")
        if self._geometry_outdated:
            text += self.tr(" Data changed after the run: results may be outdated.")
        return text

    def _populate_compliance(self, results: list[CheckResult]) -> None:
        score = compliance_score(results)
        counts = severity_counts(results)
        self.compliance_summary_label.setText(
            self.tr("Compliance score: <b>{}</b> — {}").format(
                f"{score}%" if score is not None else "–", ", ".join(self._severity_texts(counts).values())
            )
        )
        self.geometry_status_label.setText(self._geometry_status_text())

        tree = self.checks_tree
        tree.setUpdatesEnabled(False)
        try:
            tree.clear()
            bold = tree.font()
            bold.setBold(True)
            categories: dict[str, QTreeWidgetItem] = {}
            for result in results:
                definition = result.definition
                parent = categories.get(definition.category)
                if parent is None:
                    parent = QTreeWidgetItem(tree, [category_label(definition.category)])
                    parent.setFont(0, bold)
                    parent.setData(0, ROLE_CATEGORY, definition.category)
                    categories[definition.category] = parent
                parent.addChild(self._check_node(result))
            tree.expandAll()
            for category_item in categories.values():
                for i in range(category_item.childCount()):
                    child = category_item.child(i)
                    child.setExpanded(child.data(0, ROLE_STATUS) == "fail")
        finally:
            tree.setUpdatesEnabled(True)
        self._apply_check_filter()

    def show_check_category(self, category: str) -> None:
        """Refresh the dashboard and show the checks of a category in the compliance tab."""
        self.refresh()
        self.tabs.setCurrentWidget(self.tab_compliance)
        tree = self.checks_tree
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            if item.data(0, ROLE_CATEGORY) == category:
                item.setExpanded(True)
                tree.setCurrentItem(item)
                tree.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtTop)
                return

    def _check_node(self, result: CheckResult) -> QTreeWidgetItem:
        definition = result.definition
        count = "–" if result.status == "not_run" else str(len(result.items))
        node = QTreeWidgetItem(
            [definition.title, self.tr("all") if definition.level == "all" else definition.level, count]
        )
        color = STATUS_COLORS[definition.severity if result.status == "fail" else result.status]
        node.setIcon(0, status_icon(color))
        node.setToolTip(0, f"{definition.description}\n{definition.reference}")
        node.setData(0, ROLE_ID, definition.check_id)
        node.setData(0, ROLE_STATUS, result.status)
        for item in result.items[:MAX_TREE_ITEMS]:
            child = QTreeWidgetItem([item.label])
            child.setData(0, ROLE_ID, item)
            if item.table:
                child.setToolTip(0, self.tr("Double-click to show on the map"))
            node.addChild(child)
        if len(result.items) > MAX_TREE_ITEMS:
            node.addChild(QTreeWidgetItem([self.tr("… and {} more").format(len(result.items) - MAX_TREE_ITEMS)]))
        return node

    def _apply_check_filter(self, _checked: bool | None = None) -> None:
        only_failed = self.chk_only_failed.isChecked()
        tree = self.checks_tree
        for i in range(tree.topLevelItemCount()):
            category_item = tree.topLevelItem(i)
            visible_children = 0
            for j in range(category_item.childCount()):
                child = category_item.child(j)
                status = child.data(0, ROLE_STATUS)
                geometric = self.definitions[child.data(0, ROLE_ID)].geometric
                hidden = only_failed and (status == "pass" or (status == "not_run" and not geometric))
                child.setHidden(hidden)
                visible_children += not hidden
            category_item.setHidden(visible_children == 0)

    def _locate(self, tree_item: QTreeWidgetItem, _column: int = 0) -> None:
        """Select the features of a check item (or of every item of a check) in the map and zoom to them."""
        data = tree_item.data(0, ROLE_ID)
        if isinstance(data, CheckItem):
            items = [data]
        elif isinstance(data, str):
            result = next((r for r in self._results() if r.definition.check_id == data), None)
            items = result.items if result else []
        else:
            items = []

        pks_by_table: dict[str, list[int]] = defaultdict(list)
        for item in items:
            if item.table and item.pkuid is not None:
                pks_by_table[item.table].append(item.pkuid)

        first_layer: QgsVectorLayer | None = None
        for table, pks in pks_by_table.items():
            layer = self._layer(table)
            if layer is None:
                continue
            layer.selectByExpression(f'"pkuid" IN ({",".join(map(str, pks))})')
            if first_layer is None:
                first_layer = layer
        if first_layer is None:
            self._push(Qgis.MessageLevel.Info, self.tr("No map feature to show for this item"))
            return
        canvas = self.iface.mapCanvas()
        canvas.zoomToSelected(first_layer)
        canvas.flashFeatureIds(first_layer, first_layer.selectedFeatureIds())

    # ------------------------------------------------------------------ geometric checks

    def run_geometry_checks(self) -> GeometryChecksTask | None:
        """Start the geometric checks in a background task."""
        if not self._active or self._geometry_task is not None:
            return None
        self._geometry_run_id += 1
        run_id = self._geometry_run_id
        task = create_geometry_checks_task(self.prj_manager, self.definitions, self.checker.sms_site_ids())
        task.progressChanged.connect(lambda progress: self.geometry_progress.setValue(int(progress)))
        task.taskCompleted.connect(partial(self._on_geometry_done, run_id, task))
        task.taskTerminated.connect(partial(self._on_geometry_failed, run_id, task))
        self._geometry_task = task
        self.geometry_progress.setValue(0)
        self.geometry_progress.setVisible(True)
        self.btn_geometry_checks.setEnabled(False)
        QgsApplication.taskManager().addTask(task)
        return task

    def _restore_geometry_ui(self) -> None:
        self._geometry_task = None
        self.geometry_progress.setVisible(False)
        self.btn_geometry_checks.setEnabled(True)

    def _on_geometry_done(self, run_id: int, task: GeometryChecksTask) -> None:
        if run_id != self._geometry_run_id:
            return
        self._geometry_results = task.results
        self._geometry_time = datetime.now().strftime("%H:%M")
        self._geometry_outdated = False
        self._restore_geometry_ui()
        self._populate()

    def _on_geometry_failed(self, run_id: int, task: GeometryChecksTask) -> None:
        if run_id != self._geometry_run_id:
            return
        if task.exception:
            self.log(f"Geometric checks failed: {task.exception}", log_level=2)
            self._push(Qgis.MessageLevel.Critical, self.tr("Geometric checks failed: {}").format(task.exception))
        else:
            self._push(Qgis.MessageLevel.Info, self.tr("Geometric checks cancelled"))
            if self._geometry_results is not None:
                self._geometry_outdated = True
                self.geometry_status_label.setText(self._geometry_status_text())
        self._restore_geometry_ui()

    def _cancel_geometry_task(self) -> None:
        self._geometry_run_id += 1
        task = self._geometry_task
        if task is not None:
            with contextlib.suppress(RuntimeError):  # the C++ task may already be deleted
                task.cancel()
        self._restore_geometry_ui()

    # ------------------------------------------------------------------ HTML export

    def export_html(self, path: Path) -> None:
        """Write the self-contained HTML report (charts embedded as SVG)."""
        if self._stats is None:
            self.refresh()
        stats = self._stats
        if stats is None:
            return
        results = self._results()
        score = compliance_score(results)
        counts = severity_counts(results)

        report = HtmlReportBuilder(
            self.tr("MzS Tools – Project dashboard"),
            f"{self._comuni_names(stats)} – {datetime.now():%Y-%m-%d %H:%M}",
        )
        title, feedback, disclaimer = self._notice_texts()
        report.add_notice(title, [feedback.format(__uri_tracker__), disclaimer])

        report.add_section(self.tr("General"))
        report.add_key_values(self._status_rows(stats))

        report.add_section(self.tr("Study metadata"))
        metadata_rows = self._metadata_rows(stats)
        if metadata_rows:
            report.add_key_values(metadata_rows)
        else:
            report.add_key_values([(self.tr("Metadata"), self.tr("No metadata record"))])

        report.add_section(self.tr("Key figures"))
        report.add_kpis([(self._kpi_captions[key], tile.value()) for key, tile in self.kpi_tiles.items()])

        report.add_section(self.tr("Compliance"))
        report.add_key_values(
            [
                (self.tr("Compliance score"), f"{score}%" if score is not None else "–"),
                (self.tr("Errors"), str(counts["error"])),
                (self.tr("Warnings"), str(counts["warning"])),
                (self.tr("Notices"), str(counts["info"])),
                (self.tr("Geometric checks"), self._geometry_status_text()),
            ]
        )

        report.add_section(self.tr("Deliverables"))
        report.add_progress(
            [
                (row.name, row.done, row.total, " — ".join(t for t in (row.detail, row.explanation) if t))
                for row in self._deliverable_rows(stats, results)
            ]
        )

        report.add_section(self.tr("Surveys"))
        for key in SURVEY_CHARTS:
            report.add_svg(self._card_titles[key], self.charts[key].to_svg())

        report.add_section(self.tr("Zonation"))
        for key in ZONATION_CHARTS:
            if self.charts[key].has_data():
                report.add_svg(self._card_titles[key], self.charts[key].to_svg())

        report.add_section(self.tr("Checks"))
        labels = {
            "check": self.tr("Check"),
            "level": self.tr("Level"),
            "status": self.tr("Status"),
            "items": self.tr("Items"),
            "pass": self.tr("Passed"),
            "fail": self.tr("Failed"),
            "not_run": self.tr("Not run"),
            "error": self.tr("Error"),
            "warning": self.tr("Warning"),
            "info": self.tr("Notice"),
            "more": self.tr("… and {} more"),
        }
        report.add_checks(results, labels)

        path.write_text(report.build(), encoding="utf-8")

    def _on_export_html(self) -> None:
        if self._stats is None:
            self.refresh()
        if self._stats is None:
            return
        istat = self._stats.comuni[0][3] if self._stats.comuni else ""
        default = (
            Path(self.prj_manager.project_path or "")
            / "Allegati"
            / f"dashboard_{istat or 'progetto'}_{datetime.now():%Y%m%d}.html"
        )
        file_name, _filter = QFileDialog.getSaveFileName(
            self, self.tr("Export HTML report"), str(default), "HTML (*.html)"
        )
        if not file_name:
            return
        path = Path(file_name)
        if not path.suffix:
            path = path.with_suffix(".html")
        try:
            self.export_html(path)
        except OSError as exc:
            self.log(f"Cannot export the HTML report to {path}: {exc}", log_level=2)
            self._push(Qgis.MessageLevel.Critical, self.tr("Cannot export the HTML report to {}").format(path))
            return
        self._push(Qgis.MessageLevel.Success, self.tr("HTML report exported to {}").format(path))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
