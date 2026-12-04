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
from collections import Counter
from functools import partial
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
)
from qgis.gui import QgisInterface, QgsDockWidget, QgsMapTool, QgsMessageBar
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication, QModelIndex, Qt, QTimer
from qgis.PyQt.QtGui import QStandardItem, QStandardItemModel
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QTableWidgetItem,
    QToolButton,
    QWidget,
)

from ..core.mzs_project_manager import MzSProjectManager
from ..plugin_utils.logging import MzSToolsLogger
from .survey_dashboard.log_model import GRAIN_SIZE_PROFILE, SurveyLogData, default_profile, parse_float
from .survey_dashboard.log_view import SurveyLogView, format_issue
from .survey_dashboard.map_tools import SiteCaptureTool
from .survey_dashboard.record_editor import RecordEditor
from .survey_dashboard.repository import CurveRow, LayerEditError, NodeRef, SurveyRepository
from .survey_dashboard.schema import get_table_specs

FORM_CLASS, _ = uic.loadUiType(Path(__file__).parent / f"{Path(__file__).stem}.ui")

SITE_TABLES = {"puntuale": "sito_puntuale", "lineare": "sito_lineare"}
SURVEY_TABLES = {"puntuale": "indagini_puntuali", "lineare": "indagini_lineari"}
PARAM_TABLES = {"puntuale": "parametri_puntuali", "lineare": "parametri_lineari"}
PARAM_TYPE_FIELDS = {"parametri_puntuali": "tipo_parpu", "parametri_lineari": "tipo_parln"}
LINE_TABLES = ("sito_lineare", "indagini_lineari", "parametri_lineari")
TRACKED_TABLES = (
    "sito_puntuale",
    "sito_lineare",
    "indagini_puntuali",
    "indagini_lineari",
    "parametri_puntuali",
    "parametri_lineari",
    "hvsr",
    "curve",
)
CURVE_COLUMNS = ("cond_curve", "varx", "vary")
MAX_LISTED_FILES = 15  # attached files listed in the delete confirmation

ROLE_REF = Qt.ItemDataRole.UserRole  # NodeRef of the item (column 0)
ROLE_LOADED = Qt.ItemDataRole.UserRole + 1  # children already loaded (column 0)

_KEEP = object()  # sentinel: keep the current selection on reload


def _kind_of(table: str) -> str:
    return "lineare" if table in LINE_TABLES else "puntuale"


def _depth_text(top, bot) -> str:
    top_value, bot_value = parse_float(top), parse_float(bot)
    if top_value is None or bot_value is None:
        return ""
    return f" [{top_value:g}–{bot_value:g} m]"


class DockSurveyDashboard(QgsDockWidget, FORM_CLASS):
    """Dockable dashboard to browse and edit sites, surveys, parameters, curves and HVSR records,
    synchronized with the map selection and with a graphical survey log."""

    def __init__(self, iface: QgisInterface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.log = MzSToolsLogger().log
        self.setupUi(self)

        self.iface = iface
        self.prj_manager = MzSProjectManager.instance()
        self._specs = get_table_specs()
        self.repo = SurveyRepository(self.prj_manager, self._specs)

        # state
        self.editor: RecordEditor | None = None
        self._active = False
        self._loading = False  # tree being rebuilt
        self._guard_selection = False  # tree selection changed programmatically
        self._syncing = False  # map <-> tree synchronization in progress
        self._writing = False  # a repository write is in progress
        self._current_ref: NodeRef | None = None
        self._record: dict | None = None
        self._parent_record: dict | None = None
        self._draft_table: str | None = None
        self._draft_parent: NodeRef | None = None
        self._curves_dirty = False
        self._log_data: SurveyLogData | None = None
        self._layer_connections: list[tuple[QgsVectorLayer, str, object]] = []
        # issues computed since the last data reload: searching only filters the sites, it never recomputes them
        self._site_issues_cache: dict[tuple[str, str], dict] = {}
        self._survey_issues_cache: dict[NodeRef, list] = {}
        self._tracked_layer_ids: set[str] = set()
        self._project_connected = False
        self._capture_tool: SiteCaptureTool | None = None
        self._capture_table: str | None = None
        self._previous_map_tool: QgsMapTool | None = None

        # message bar
        self.msg_bar = QgsMessageBar(self.dockWidgetContents)
        self.verticalLayout.insertWidget(0, self.msg_bar)

        # toolbar icons
        self.btn_new_site.setIcon(QgsApplication.getThemeIcon("mActionCapturePoint.svg"))
        self.btn_zoom.setIcon(QgsApplication.getThemeIcon("mActionZoomToSelected.svg"))
        self.btn_sync_selection.setIcon(QgsApplication.getThemeIcon("mActionSelect.svg"))
        self.btn_refresh.setIcon(QgsApplication.getThemeIcon("mActionRefresh.svg"))
        self.btn_site_issues.setIcon(QgsApplication.getThemeIcon("mIconWarning.svg"))
        for button in (
            self.btn_new_site,
            self.btn_zoom,
            self.btn_sync_selection,
            self.btn_site_issues,
            self.btn_refresh,
        ):
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        # action buttons: icons, and allowed to shrink below their text (clipping it, the icon and the tooltip
        # stay), so that long (translated) texts do not force the minimum width of the dock
        action_buttons = {
            self.btn_save: "mActionSaveEdits.svg",
            self.btn_revert: "mActionUndo.svg",
            self.btn_delete: "mActionDeleteSelectedFeatures.svg",
            self.btn_add_child: "symbologyAdd.svg",
            self.btn_compute_quote: "mActionCalculateField.svg",
            self.btn_curve_add: "symbologyAdd.svg",
            self.btn_curve_remove: "symbologyRemove.svg",
            self.btn_curve_save: "mActionSaveEdits.svg",
            self.btn_export_log: "mActionFileSave.svg",
        }
        for button, icon_name in action_buttons.items():
            button.setIcon(QgsApplication.getThemeIcon(icon_name))
            if not button.toolTip():
                button.setToolTip(button.text())
            button.setSizePolicy(QSizePolicy.Policy.Preferred, button.sizePolicy().verticalPolicy())
            button.setMinimumWidth(button.iconSize().width() + 12)

        # tree
        self.tree_model = QStandardItemModel(self)
        self.tree_model.setHorizontalHeaderLabels([self.tr("ID"), self.tr("Details")])
        self.tree_view.setModel(self.tree_model)
        self.tree_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree_view.header().setStretchLastSection(True)
        self.tree_view.setColumnWidth(0, 200)
        self.tree_view.selectionModel().currentChanged.connect(self._on_current_changed)
        self.tree_view.expanded.connect(self._on_expanded)

        # survey log
        self.log_view = SurveyLogView(self.log_container)
        self.log_container.layout().addWidget(self.log_view)
        self.log_profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        self.btn_export_log.clicked.connect(self._on_export_log)

        # curves
        curve_spec = self._specs["curve"]
        labels = {f.name: f.label for f in curve_spec.fields}
        self.curve_table.setHorizontalHeaderLabels([labels[name] for name in CURVE_COLUMNS])
        self.curve_table.itemChanged.connect(self._on_curve_item_changed)
        self.btn_curve_add.clicked.connect(self._on_curve_add)
        self.btn_curve_remove.clicked.connect(self._on_curve_remove)
        self.btn_curve_save.clicked.connect(self._on_curve_save)

        # add child menu (only used for HVSR surveys, which accept parameters and HVSR records)
        self._add_child_menu = QMenu(self.btn_add_child)
        self._add_child_menu.addAction(self.tr("Parameter")).triggered.connect(
            lambda: self._start_draft(PARAM_TABLES["puntuale"])
        )
        self._add_child_menu.addAction(self.tr("HVSR record")).triggered.connect(lambda: self._start_draft("hvsr"))

        # buttons
        self.btn_save.clicked.connect(self._on_save)
        self.btn_revert.clicked.connect(self._on_revert)
        self.btn_delete.clicked.connect(self._on_delete)
        self.btn_add_child.clicked.connect(self._on_add_child)
        self.btn_compute_quote.clicked.connect(self._on_compute_quote)
        self.btn_new_site.clicked.connect(self._on_new_site)
        self.btn_zoom.clicked.connect(self._on_zoom)
        self.btn_refresh.clicked.connect(self._on_refresh)
        self.btn_site_issues.toggled.connect(lambda _checked: self._reload())
        self.radio_puntuali.toggled.connect(self._on_kind_changed)
        self.search_edit.textChanged.connect(self._on_search_changed)

        # delayed reload (external edits)
        self.reload_timer = QTimer(self)
        self.reload_timer.setSingleShot(True)
        self.reload_timer.setInterval(300)
        self.reload_timer.timeout.connect(self._on_reload_timeout)

        # delayed filtering of the site list (search)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(self._on_search_timeout)

        self.dockWidgetContents.setEnabled(False)
        self._clear_detail()

    def tr(self, message: str, disambiguation: str | None = None, n: int = -1) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message, disambiguation, n)

    # ------------------------------------------------------------------ project / layers

    def on_project_changed(self) -> None:
        """Reconnect to the layers of the new project, or disable the dock when no usable MzS project is open."""
        self._end_capture()
        self._disconnect_layers()
        self.repo.clear_cache()
        self.msg_bar.clearWidgets()
        self._connect_project_signals()

        self._active = bool(self.prj_manager.is_mzs_project and not self.prj_manager.project_updateable)
        self._current_ref = None
        self._draft_table = None
        self._draft_parent = None
        self._curves_dirty = False

        if self._active:
            self._connect_layers()
            self.dockWidgetContents.setEnabled(True)
            self._reload(select=None, refresh_editor=True)
        else:
            self._deactivate()

    def _deactivate(self) -> None:
        """Stop reloading, empty the tree and disable the contents until a usable MzS project is opened."""
        self._active = False
        self.reload_timer.stop()
        self.search_timer.stop()
        self._loading = True
        try:
            self.tree_model.removeRows(0, self.tree_model.rowCount())
        finally:
            self._loading = False
        self._clear_detail()
        self.dockWidgetContents.setEnabled(False)

    def _on_project_cleared(self) -> None:
        # the project manager closes its DB connection on clear, and loading the next project may run
        # the event loop (e.g. an authentication dialog) before check_project calls on_project_changed
        self._end_capture()
        self._disconnect_layers()
        self._current_ref = None
        self._deactivate()

    def cleanup(self) -> None:
        """Disconnect from all signals; called when the plugin is unloaded."""
        self.reload_timer.stop()
        self.search_timer.stop()
        self._end_capture()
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
        for table in TRACKED_TABLES:
            layer = self._layer(table)
            if layer is None:
                continue
            slot = self._on_layer_committed
            layer.afterCommitChanges.connect(slot)
            self._layer_connections.append((layer, "afterCommitChanges", slot))
            if table in SITE_TABLES.values():
                slot = partial(self._on_map_selection_changed, table)
                layer.selectionChanged.connect(slot)
                self._layer_connections.append((layer, "selectionChanged", slot))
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
        if not self._writing:
            self.reload_timer.start()

    def _on_reload_timeout(self) -> None:
        if not self._active:
            return
        self._connect_layers()
        self._reload()

    # ------------------------------------------------------------------ tree

    def _current_kind(self) -> str:
        return "puntuale" if self.radio_puntuali.isChecked() else "lineare"

    def _set_kind(self, kind: str) -> None:
        radio = self.radio_puntuali if kind == "puntuale" else self.radio_lineari
        if radio.isChecked():
            return
        self.radio_puntuali.blockSignals(True)
        self.radio_lineari.blockSignals(True)
        try:
            radio.setChecked(True)
        finally:
            self.radio_puntuali.blockSignals(False)
            self.radio_lineari.blockSignals(False)

    def _icon(self, name: str):
        return QgsApplication.getThemeIcon(name)

    def _make_row(self, ref: NodeRef, text: str, details: str, icon_name: str) -> list[QStandardItem]:
        item = QStandardItem(text)
        item.setIcon(self._icon(icon_name))
        item.setEditable(False)
        item.setData(ref, ROLE_REF)
        item.setData(False, ROLE_LOADED)
        detail_item = QStandardItem(details)
        detail_item.setEditable(False)
        return [item, detail_item]

    def _tipo_ind_label(self, kind: str, record: dict) -> str:
        tipo = record.get("tipo_ind")
        if tipo is None:
            return ""
        options = dict(self.repo.tipo_ind_options(kind, record.get("classe_ind")))  # type: ignore[arg-type]
        return options.get(tipo, str(tipo))

    def _rebuild_sites(self) -> None:
        kind = self._current_kind()
        table = SITE_TABLES[kind]
        icon_name = "mIconPointLayer.svg" if kind == "puntuale" else "mIconLineLayer.svg"
        search = self.search_edit.text().strip()
        self._loading = True
        try:
            self.tree_model.removeRows(0, self.tree_model.rowCount())
            for pkuid, site_id, indirizzo, n_surveys in self.repo.list_sites(kind, search):  # type: ignore[arg-type]
                text = f"{site_id} ({indirizzo})" if indirizzo else str(site_id)
                row = self._make_row(NodeRef(table, pkuid), text, self.tr("%n survey(s)", None, n_surveys), icon_name)
                if n_surveys:
                    row[0].appendRow([QStandardItem(""), QStandardItem("")])  # dummy child: lazy loading
                else:
                    row[0].setData(True, ROLE_LOADED)
                if self.btn_site_issues.isChecked():
                    self._set_site_issues(row[1], kind, site_id)
                self.tree_model.appendRow(row)
        finally:
            self._loading = False

    def _on_expanded(self, index: QModelIndex) -> None:
        item = self.tree_model.itemFromIndex(index.sibling(index.row(), 0))
        if item is None or item.data(ROLE_LOADED):
            return
        ref = item.data(ROLE_REF)
        if not isinstance(ref, NodeRef) or ref.table not in SITE_TABLES.values():
            return
        self._load_site_children(item, ref)

    def _load_site_children(self, item: QStandardItem, ref: NodeRef) -> None:
        kind = _kind_of(ref.table)
        site = self.repo.get_record(ref.table, ref.pkuid)
        item.removeRows(0, item.rowCount())
        item.setData(True, ROLE_LOADED)
        if site is None:
            return
        survey_table = SURVEY_TABLES[kind]
        survey_spec = self._specs[survey_table]
        for survey in self.repo.list_children(survey_table, site[self._specs[ref.table].id_field]):  # type: ignore[index]
            survey_ref = NodeRef(survey_table, survey["pkuid"])
            label = self._tipo_ind_label(kind, survey) + _depth_text(survey.get("prof_top"), survey.get("prof_bot"))
            row = self._make_row(survey_ref, str(survey[survey_spec.id_field]), label.strip(), "mIconTableLayer.svg")
            row[0].setData(True, ROLE_LOADED)
            self._set_survey_issues(row[1], survey_ref)
            item.appendRow(row)
            for child_table in survey_spec.children:
                self._append_survey_children(row[0], child_table, survey[survey_spec.id_field])  # type: ignore[index]

    def _append_survey_children(self, survey_item: QStandardItem, child_table: str, survey_id: str) -> None:
        spec = self._specs[child_table]
        for record in self.repo.list_children(child_table, survey_id):
            child_ref = NodeRef(child_table, record["pkuid"])
            if child_table == "hvsr":
                f0 = parse_float(record.get("f0"))
                text = f"HVSR #{record['pkuid']}"
                details = f"f0 = {f0:g}" if f0 is not None else ""
            else:
                text = str(record[spec.id_field])  # type: ignore[index]
                tipo = record.get(PARAM_TYPE_FIELDS[child_table]) or ""
                valore = record.get("valore")
                details = f"{tipo}: {valore}" if valore not in (None, "") else str(tipo)
                details += _depth_text(record.get("prof_top"), record.get("prof_bot"))
            row = self._make_row(child_ref, text, details, "mIconFieldFloat.svg")
            row[0].setData(True, ROLE_LOADED)
            survey_item.appendRow(row)

    def _set_site_issues(self, detail_item: QStandardItem, kind: str, site_id: str) -> None:
        """Flag a site whose surveys have issues, listing them in the tooltip."""
        key = (kind, site_id)
        site_issues = self._site_issues_cache.get(key)
        if site_issues is None:
            try:
                site_issues = self.repo.site_issues(kind, site_id)  # type: ignore[arg-type]
            except Exception as exc:  # noqa: BLE001 - a broken site must not prevent loading the tree
                self.log(f"Cannot check site {site_id}: {exc}", log_level=1)
                return
            self._site_issues_cache[key] = site_issues
        if site_issues:
            detail_item.setIcon(self._icon("mIconWarning.svg"))
            detail_item.setToolTip(
                "\n".join(
                    f"{survey_id}: {format_issue(issue)}"
                    for survey_id, issues in site_issues.items()
                    for issue in issues
                )
            )

    def _set_survey_issues(self, detail_item: QStandardItem, survey_ref: NodeRef) -> None:
        issues = self._survey_issues_cache.get(survey_ref)
        if issues is None:
            try:
                issues = self.repo.indagine_issues(survey_ref)
            except Exception as exc:  # noqa: BLE001 - a broken survey must not prevent loading the tree
                self.log(f"Cannot check survey {survey_ref}: {exc}", log_level=1)
                return
            self._survey_issues_cache[survey_ref] = issues
        if issues:
            detail_item.setIcon(self._icon("mIconWarning.svg"))
            detail_item.setToolTip("\n".join(format_issue(issue) for issue in issues))

    def _item_ref(self, index: QModelIndex) -> NodeRef | None:
        if not index.isValid():
            return None
        item = self.tree_model.itemFromIndex(index.sibling(index.row(), 0))
        ref = item.data(ROLE_REF) if item is not None else None
        return ref if isinstance(ref, NodeRef) else None

    def _find_item(self, ref: NodeRef, parent: QStandardItem | None = None) -> QStandardItem | None:
        parent = parent or self.tree_model.invisibleRootItem()
        for row in range(parent.rowCount()):
            item = parent.child(row, 0)
            if item is None:
                continue
            if item.data(ROLE_REF) == ref:
                return item
            if item.hasChildren():
                found = self._find_item(ref, item)
                if found is not None:
                    return found
        return None

    def _parent_ref(self, table: str, record: dict) -> NodeRef | None:
        spec = self._specs[table]
        if spec.parent_table is None or spec.parent_fk is None:
            return None
        parent_spec = self._specs[spec.parent_table]
        pkuid = self.prj_manager.db.execute_query(
            f"SELECT pkuid FROM {parent_spec.table} WHERE {parent_spec.id_field} = ?",  # nosec B608
            (record.get(spec.parent_fk),),
            fetch_mode="value",
        )
        return NodeRef(parent_spec.table, pkuid) if pkuid is not None else None

    def _ancestor_chain(self, ref: NodeRef) -> list[NodeRef] | None:
        """Return [site, ..., ref], or None if the chain cannot be resolved up to a site."""
        chain = [ref]
        while self._specs[chain[0].table].parent_table is not None:
            record = self.repo.get_record(chain[0].table, chain[0].pkuid)
            parent = self._parent_ref(chain[0].table, record) if record is not None else None
            if parent is None:
                return None
            chain.insert(0, parent)
        return chain

    def _select_ref(self, ref: NodeRef, quiet: bool = False, reveal: bool = True) -> bool:
        """Select a node in the tree, loading/expanding what is needed.

        quiet: do not run the selection handler (no discard prompt, no editor reload).
        reveal: if the site is not listed, switch kind / clear the search and reload the sites."""
        chain = self._ancestor_chain(ref)
        if chain is None:
            return False
        site_ref = chain[0]
        site_item = self._find_item(site_ref)
        if site_item is None:
            if not reveal:
                return False
            self._set_kind(_kind_of(site_ref.table))
            if self.search_edit.text():
                self.search_edit.blockSignals(True)
                self.search_edit.clear()
                self.search_edit.blockSignals(False)
            self._rebuild_sites()
            site_item = self._find_item(site_ref)
            if site_item is None:
                return False
        if ref != site_ref:
            self.tree_view.expand(site_item.index())
        item = self._find_item(ref)
        if item is None:
            return False
        if quiet:
            self._guard_selection = True
        try:
            self.tree_view.setCurrentIndex(item.index())
            self.tree_view.scrollTo(item.index())
        finally:
            self._guard_selection = False
        return True

    def _on_current_changed(self, current: QModelIndex, previous: QModelIndex) -> None:
        if self._guard_selection or self._loading:
            return
        ref = self._item_ref(current)
        if ref is not None and ref == self._current_ref and self._draft_table is None:
            return  # same node (e.g. moved to the other column)
        if not self._confirm_discard():
            self._guard_selection = True
            try:
                if previous.isValid():
                    self.tree_view.setCurrentIndex(previous)
                else:
                    self.tree_view.selectionModel().clear()
            finally:
                self._guard_selection = False
            return
        self._show_node(ref)
        if ref is not None:
            self._sync_map_from_tree(ref)

    def _confirm_discard(self) -> bool:
        dirty = (self.editor is not None and self.editor.is_dirty()) or self._curves_dirty
        if not dirty:
            return True
        reply = QMessageBox.question(
            self,
            self.tr("MzS Tools"),
            self.tr("Discard unsaved changes?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _expanded_site_pkuids(self) -> set[int]:
        expanded = set()
        for row in range(self.tree_model.rowCount()):
            item = self.tree_model.item(row, 0)
            if item is not None and self.tree_view.isExpanded(item.index()):
                expanded.add(item.data(ROLE_REF).pkuid)
        return expanded

    def _reload(self, select=_KEEP, refresh_editor: bool = False, refresh_data: bool = True) -> None:
        """Rebuild the tree, keeping (or setting) the selection.

        With unsaved edits or a draft in the editor, the editor is left untouched unless refresh_editor is set.
        refresh_data=False reuses the issues computed by the previous reload (the data did not change)."""
        if not self._active:
            return
        if refresh_data:
            self._site_issues_cache.clear()
            self._survey_issues_cache.clear()
        keep_editor = not refresh_editor and (
            self._draft_table is not None or (self.editor is not None and self.editor.is_dirty()) or self._curves_dirty
        )
        if select is _KEEP:
            target = self._draft_parent if self._draft_table is not None else self._current_ref
        else:
            target = select
        expanded = self._expanded_site_pkuids()
        self._rebuild_sites()
        for row in range(self.tree_model.rowCount()):
            item = self.tree_model.item(row, 0)
            if item is not None and item.data(ROLE_REF).pkuid in expanded:
                self.tree_view.expand(item.index())

        found = target is not None and self._select_ref(target, quiet=True, reveal=select is not _KEEP)
        if keep_editor:
            return
        if found and target is not None:
            self._show_node(target)
        else:
            self._current_ref = None
            self._clear_detail()

    def _on_refresh(self) -> None:
        self.repo.clear_cache()
        self._reload()

    def _on_kind_changed(self, _checked: bool) -> None:
        if not self._confirm_discard():
            self._set_kind("lineare" if self._current_kind() == "puntuale" else "puntuale")
            return
        self._reload(select=None, refresh_editor=True)

    def _on_search_changed(self, _text: str) -> None:
        self.search_timer.start()

    def _on_search_timeout(self) -> None:
        self._reload(refresh_data=False)

    # ------------------------------------------------------------------ detail panel

    def _push(self, level, text: str, duration: int = 6) -> None:
        self.msg_bar.pushMessage(text, level, duration)

    def _new_editor(self, table: str) -> RecordEditor:
        editor = RecordEditor(self._specs[table], self.repo, _kind_of(table), self.record_scroll)
        editor.changed.connect(self._update_buttons)
        self.record_scroll.setWidget(editor)  # deletes the previous editor
        self.editor = editor
        return editor

    def _clear_detail(self) -> None:
        self.editor = None
        self._record = None
        self._parent_record = None
        self._draft_table = None
        self._draft_parent = None
        self._curves_dirty = False
        self.record_scroll.setWidget(QWidget())
        self.summary_label.setText(self.tr("Select a site, survey or parameter in the tree."))
        self._set_tab_visible(self.tab_log, False)
        self._set_tab_visible(self.tab_curve, False)
        self.detail_tabs.setCurrentIndex(self.detail_tabs.indexOf(self.tab_record))
        self._update_buttons()

    def _set_tab_visible(self, tab: QWidget, visible: bool) -> None:
        self.detail_tabs.setTabVisible(self.detail_tabs.indexOf(tab), visible)

    def _update_tabs(self, table: str | None, is_draft: bool) -> None:
        is_survey = table in SURVEY_TABLES.values()
        is_param = table in PARAM_TABLES.values()
        self._set_tab_visible(self.tab_log, (is_survey or is_param) and not is_draft)
        self._set_tab_visible(self.tab_curve, table == "parametri_puntuali" and not is_draft)
        if not self.detail_tabs.isTabVisible(self.detail_tabs.currentIndex()):
            self.detail_tabs.setCurrentIndex(self.detail_tabs.indexOf(self.tab_record))

    def _show_node(self, ref: NodeRef | None) -> None:
        """Show the record of a tree node in the detail panel."""
        self._draft_table = None
        self._draft_parent = None
        self._curves_dirty = False
        record = self.repo.get_record(ref.table, ref.pkuid) if ref is not None else None
        if ref is None or record is None:
            self._current_ref = None
            self._clear_detail()
            return
        parent_record = None
        parent_ref = self._parent_ref(ref.table, record)
        if parent_ref is not None:
            parent_record = self.repo.get_record(parent_ref.table, parent_ref.pkuid)
        self._current_ref = ref
        self._record = record
        self._parent_record = parent_record

        editor = self._new_editor(ref.table)
        editor.load(record, parent_record, False, self.repo.count_descendants(ref) > 0)
        self.summary_label.setText(self._summary_html(ref, record))
        self._update_tabs(ref.table, False)
        if ref.table in SURVEY_TABLES.values() or ref.table in PARAM_TABLES.values():
            self._refresh_log(ref)
        if ref.table == "parametri_puntuali":
            self._load_curves(record)
        self._update_buttons()

    def _summary_html(self, ref: NodeRef, record: dict) -> str:
        spec = self._specs[ref.table]
        kind = _kind_of(ref.table)
        title = html.escape(str(record[spec.id_field])) if spec.id_field else f"{html.escape(spec.label)} #{ref.pkuid}"
        text = f"<b>{title}</b>"
        if ref.table in SITE_TABLES.values():
            surveys = self.repo.list_children(SURVEY_TABLES[kind], record[spec.id_field])  # type: ignore[index]
            counts = Counter(str(s.get("tipo_ind") or "?") for s in surveys)
            if counts:
                detail = ", ".join(f"{code} × {n}" for code, n in sorted(counts.items()))
                text += "<br>" + self.tr("%n survey(s)", None, len(surveys)) + f": {html.escape(detail)}"
            else:
                text += "<br>" + self.tr("%n survey(s)", None, 0)
        elif ref.table in SURVEY_TABLES.values():
            params = self.repo.list_children(PARAM_TABLES[kind], record[spec.id_field])  # type: ignore[index]
            type_field = PARAM_TYPE_FIELDS[PARAM_TABLES[kind]]
            counts = Counter(str(p.get(type_field) or "?") for p in params)
            text += "<br>" + html.escape(self._tipo_ind_label(kind, record))
            if counts:
                detail = ", ".join(f"{code} × {n}" for code, n in sorted(counts.items()))
                text += "<br>" + self.tr("Parameters: {}").format(html.escape(detail))
            tops = [v for v in (parse_float(p.get("prof_top")) for p in params) if v is not None]
            bots = [v for v in (parse_float(p.get("prof_bot")) for p in params) if v is not None]
            if tops and bots:
                text += "<br>" + self.tr("Depth range: {:g}–{:g} m").format(min(tops), max(bots))
        return text

    def _update_buttons(self) -> None:
        has_editor = self.editor is not None
        is_draft = self._draft_table is not None
        table = self._draft_table if is_draft else (self._current_ref.table if self._current_ref else None)
        can_commit = has_editor and (is_draft or self.editor.is_dirty())  # type: ignore[union-attr]
        self.btn_save.setEnabled(can_commit)
        self.btn_revert.setEnabled(can_commit)
        self.btn_delete.setEnabled(has_editor and not is_draft)
        self.btn_compute_quote.setEnabled(table in ("indagini_puntuali", "parametri_puntuali"))
        self.btn_zoom.setEnabled(self._site_ref() is not None)
        self._configure_add_child(is_draft)

    def _configure_add_child(self, is_draft: bool) -> None:
        button = self.btn_add_child
        ref = self._current_ref
        menu = None
        enabled = False
        text = self.tr("Add child")
        if ref is not None and not is_draft and self._record is not None:
            if ref.table in SITE_TABLES.values():
                enabled, text = True, self.tr("Add survey")
            elif ref.table in SURVEY_TABLES.values():
                enabled, text = True, self.tr("Add parameter")
                if ref.table == "indagini_puntuali" and self._record.get("tipo_ind") == "HVSR":
                    menu = self._add_child_menu
                    text = self.tr("Add child")
        button.setText(text)
        button.setToolTip(text)
        button.setEnabled(enabled)
        button.setMenu(menu)
        button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
            if menu is not None
            else QToolButton.ToolButtonPopupMode.DelayedPopup
        )

    # ------------------------------------------------------------------ survey log

    def _refresh_log(self, ref: NodeRef) -> None:
        try:
            data = self.repo.build_log_data(ref)
            survey_ref = ref
            if ref.table in PARAM_TABLES.values() and self._record is not None:
                survey_ref = self._parent_ref(ref.table, self._record) or ref
            issues = self.repo.indagine_issues(survey_ref) if survey_ref.table in SURVEY_TABLES.values() else []
        except (LayerEditError, KeyError) as exc:
            self.log(f"Cannot build the survey log of {ref}: {exc}", log_level=1)
            self._log_data = None
            self.log_view.set_data(None, None)
            self.log_issues_list.clear()
            self.log_issues_list.setVisible(False)
            return
        self._log_data = data
        types = sorted(data.profiles)
        self.log_profile_combo.blockSignals(True)
        self.log_profile_combo.clear()
        for code in types:
            unit = data.profile_units.get(code, "")
            self.log_profile_combo.addItem(f"{code} [{unit}]" if unit else code, code)
        default = default_profile(types)
        if data.grain_size:
            # the grain size of the samples is more readable than each of its fractions on its own
            self.log_profile_combo.insertItem(0, self.tr("Grain size [%]"), GRAIN_SIZE_PROFILE)
            default = GRAIN_SIZE_PROFILE
        if default is not None:
            self.log_profile_combo.setCurrentIndex(self.log_profile_combo.findData(default))
        self.log_profile_combo.setEnabled(bool(types))
        self.log_profile_combo.blockSignals(False)
        self.log_view.set_data(data, default)

        self.log_issues_list.clear()
        for issue in issues:
            icon_name = "mMessageLogCritical.svg" if issue.severity == "error" else "mIconWarning.svg"
            item = QListWidgetItem(self._icon(icon_name), format_issue(issue))
            self.log_issues_list.addItem(item)
        # an empty list would only take space from the log
        self.log_issues_list.setVisible(bool(issues))

    def _on_profile_changed(self, _index: int) -> None:
        if self._log_data is not None:
            self.log_view.set_data(self._log_data, self.log_profile_combo.currentData())

    def _on_export_log(self) -> None:
        if self._log_data is None:
            return
        project_path = self.prj_manager.project_path or Path.home()
        default_path = project_path / "Allegati" / f"{self._log_data.title}_log.png"
        path, selected_filter = QFileDialog.getSaveFileName(
            self, self.tr("Export survey log"), str(default_path), "PNG (*.png);;SVG (*.svg)"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() not in (".png", ".svg"):
            target = target.with_suffix(".svg" if "svg" in selected_filter.lower() else ".png")
        if self.log_view.export_image(target):
            self._push(Qgis.MessageLevel.Success, self.tr("Survey log exported to {}").format(target))
        else:
            self._push(Qgis.MessageLevel.Critical, self.tr("Cannot export the survey log to {}").format(target))

    # ------------------------------------------------------------------ curves

    def _add_curve_row(self, record: dict | None) -> None:
        row = self.curve_table.rowCount()
        self.curve_table.insertRow(row)
        for column, name in enumerate(CURVE_COLUMNS):
            value = record.get(name) if record else None
            item = QTableWidgetItem("" if value is None else str(value))
            if column == 0:
                item.setData(Qt.ItemDataRole.UserRole, record["pkuid"] if record else None)
            self.curve_table.setItem(row, column, item)

    def _load_curves(self, record: dict) -> None:
        self.curve_table.blockSignals(True)
        try:
            self.curve_table.setRowCount(0)
            for curve in self.repo.list_children("curve", record["id_parpu"]):
                self._add_curve_row(curve)
        finally:
            self.curve_table.blockSignals(False)
        self._curves_dirty = False

    def _on_curve_item_changed(self, _item: QTableWidgetItem) -> None:
        self._curves_dirty = True

    def _on_curve_add(self) -> None:
        self.curve_table.blockSignals(True)
        try:
            self._add_curve_row(None)
        finally:
            self.curve_table.blockSignals(False)
        self._curves_dirty = True
        self.curve_table.setCurrentCell(self.curve_table.rowCount() - 1, 0)

    def _on_curve_remove(self) -> None:
        rows = {index.row() for index in self.curve_table.selectedIndexes()}
        if not rows and self.curve_table.currentRow() >= 0:
            rows = {self.curve_table.currentRow()}
        for row in sorted(rows, reverse=True):
            self.curve_table.removeRow(row)
        if rows:
            self._curves_dirty = True

    def _on_curve_save(self) -> None:
        if self._current_ref is None or self._current_ref.table != "parametri_puntuali" or self._record is None:
            return
        rows: list[CurveRow] = []
        for row in range(self.curve_table.rowCount()):
            cells = []
            for column in range(len(CURVE_COLUMNS)):
                item = self.curve_table.item(row, column)
                text = item.text().strip() if item is not None else ""
                value = parse_float(text)
                if text and value is None:
                    self._push(
                        Qgis.MessageLevel.Critical,
                        self.tr("Invalid number in row {}, column {}").format(row + 1, column + 1),
                    )
                    return
                cells.append(value)
            first = self.curve_table.item(row, 0)
            pkuid = first.data(Qt.ItemDataRole.UserRole) if first is not None else None
            if pkuid is None and all(v is None for v in cells):
                continue  # empty new row
            rows.append(CurveRow(pkuid, cells[0], cells[1], cells[2]))
        self._writing = True
        try:
            self.repo.save_curves(self._record["id_parpu"], rows)
        except LayerEditError as exc:
            self._push(Qgis.MessageLevel.Critical, str(exc))
            return
        finally:
            self._writing = False
        self._load_curves(self._record)
        self._push(Qgis.MessageLevel.Success, self.tr("Curves saved"), 3)

    # ------------------------------------------------------------------ buttons

    def _field_label(self, table: str, name: str) -> str:
        return next((f.label for f in self._specs[table].fields if f.name == name), name)

    def _issue_lines(self, table: str, issues: dict[str, list[str]]) -> str:
        return "\n".join(
            f"{self._field_label(table, name)}: {'; '.join(map(str, msgs))}" if name else "; ".join(map(str, msgs))
            for name, msgs in issues.items()
        )

    def _on_save(self) -> None:
        editor = self.editor
        if editor is None:
            return
        is_draft = self._draft_table is not None
        if is_draft:
            table = self._draft_table
        elif self._current_ref is not None:
            table = self._current_ref.table
        else:
            return
        assert table is not None
        pkuid = None if is_draft or self._current_ref is None else self._current_ref.pkuid

        values, parse_errors = editor.values()
        if parse_errors:
            editor.show_issues({}, {})
            self._push(Qgis.MessageLevel.Critical, self._issue_lines(table, {k: [v] for k, v in parse_errors.items()}))
            return
        try:
            hard, soft = self.repo.validate(table, values, pkuid)
        except LayerEditError as exc:
            self._push(Qgis.MessageLevel.Critical, str(exc))
            return
        editor.show_issues(hard, soft)
        if hard:
            self._push(Qgis.MessageLevel.Critical, self._issue_lines(table, hard), 10)
            return

        self._writing = True
        try:
            if is_draft:
                saved_pkuid = self.repo.create_record(table, values)
            else:
                assert pkuid is not None
                self.repo.update_record(table, pkuid, values)
                saved_pkuid = pkuid
        except LayerEditError as exc:
            self._push(Qgis.MessageLevel.Critical, str(exc), 10)
            return
        finally:
            self._writing = False

        for path in editor.files_to_delete():
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                self._push(
                    Qgis.MessageLevel.Warning, self.tr("Unable to delete the file '{}': {}").format(path, exc), 10
                )
        self._draft_table = None
        self._draft_parent = None
        self.repo.clear_cache()
        self._reload(select=NodeRef(table, saved_pkuid), refresh_editor=True)
        if soft:
            self._push(Qgis.MessageLevel.Warning, self._issue_lines(table, soft), 10)
        else:
            self._push(Qgis.MessageLevel.Success, self.tr("Record saved"), 3)

    def _on_revert(self) -> None:
        if self._draft_table is not None:
            parent = self._draft_parent
            self._draft_table = None
            self._draft_parent = None
            self._reload(select=parent, refresh_editor=True)
        else:
            self._reload(select=self._current_ref, refresh_editor=True)

    def _on_delete(self) -> None:
        ref = self._current_ref
        if ref is None or self._record is None or self._draft_table is not None:
            return
        spec = self._specs[ref.table]
        label = str(self._record[spec.id_field]) if spec.id_field else f"{spec.label} #{ref.pkuid}"
        n_related = self.repo.count_descendants(ref)
        reply = QMessageBox.question(
            self,
            self.tr("Delete record"),
            self.tr("Delete {}? {} related records will also be deleted.").format(label, n_related),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        attachments = self.repo.deletable_attachments(ref)
        delete_files = False
        if attachments:
            project_path = self.prj_manager.project_path
            names = [str(p.relative_to(project_path.resolve())) if project_path else str(p) for p in attachments]
            shown = "\n".join(names[:MAX_LISTED_FILES]) + ("\n…" if len(names) > MAX_LISTED_FILES else "")
            delete_files = (
                QMessageBox.question(
                    self,
                    self.tr("Delete attached files"),
                    self.tr("Also delete the {} files attached to the deleted records?").format(len(names))
                    + f"\n\n{shown}",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                == QMessageBox.StandardButton.Yes
            )
        parent_ref = self._parent_ref(ref.table, self._record)
        self._writing = True
        try:
            self.repo.delete_record(ref)
        except LayerEditError as exc:
            self._push(Qgis.MessageLevel.Critical, str(exc), 10)
            return
        finally:
            self._writing = False
        self._current_ref = None
        self._reload(select=parent_ref, refresh_editor=True)
        if delete_files:
            for path in attachments:
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    self._push(
                        Qgis.MessageLevel.Warning, self.tr("Unable to delete the file '{}': {}").format(path, exc), 10
                    )

    def _on_add_child(self) -> None:
        ref = self._current_ref
        if ref is None:
            return
        if ref.table in SITE_TABLES.values():
            self._start_draft(SURVEY_TABLES[_kind_of(ref.table)])
        elif ref.table in SURVEY_TABLES.values():
            self._start_draft(PARAM_TABLES[_kind_of(ref.table)])

    def _start_draft(self, child_table: str) -> None:
        """Open an empty form for a new child record of the current node."""
        parent_ref = self._current_ref
        if parent_ref is None or not self._confirm_discard():
            return
        parent_record = self.repo.get_record(parent_ref.table, parent_ref.pkuid)
        if parent_record is None:
            return
        self._draft_table = child_table
        self._draft_parent = parent_ref
        self._record = None
        self._parent_record = parent_record
        self._curves_dirty = False
        editor = self._new_editor(child_table)
        editor.load(None, parent_record, True, False)
        parent_spec = self._specs[parent_ref.table]
        parent_label = parent_record[parent_spec.id_field] if parent_spec.id_field else parent_ref.pkuid
        self.summary_label.setText(
            f"<b>{html.escape(self.tr('New record'))}</b>: {html.escape(self._specs[child_table].label)}"
            f"<br>{html.escape(str(parent_label))}"
        )
        self._update_tabs(child_table, True)
        self._update_buttons()

    def _site_record_for_quote(self, table: str) -> dict | None:
        parent = self._parent_record
        if parent is None:
            return None
        if table == "indagini_puntuali":
            return parent
        if table == "parametri_puntuali":
            site_ref = self._parent_ref("indagini_puntuali", parent)
            return self.repo.get_record(site_ref.table, site_ref.pkuid) if site_ref else None
        return None

    def _on_compute_quote(self) -> None:
        editor = self.editor
        table = self._draft_table or (self._current_ref.table if self._current_ref else None)
        if editor is None or table not in ("indagini_puntuali", "parametri_puntuali"):
            return
        values, _errors = editor.values()
        site = self._site_record_for_quote(table)
        quota = parse_float(site.get("quota_slm")) if site else None
        top = parse_float(values.get("prof_top"))
        bot = parse_float(values.get("prof_bot"))
        if quota is None or (top is None and bot is None):
            self._push(
                Qgis.MessageLevel.Info,
                self.tr("The site elevation and the top/bottom depths are needed to compute the elevations."),
            )
            return
        computed = {}
        if top is not None:
            computed["quota_slm_top"] = round(quota - top, 2)
        if bot is not None:
            computed["quota_slm_bot"] = round(quota - bot, 2)
        editor.set_values(computed)
        self._update_buttons()

    # ------------------------------------------------------------------ map

    def _site_ref(self) -> NodeRef | None:
        ref = self._draft_parent if self._draft_table is not None else self._current_ref
        if ref is None:
            return None
        if ref.table in SITE_TABLES.values():
            return ref
        chain = self._ancestor_chain(ref)
        return chain[0] if chain else None

    def _fid_of(self, layer: QgsVectorLayer, pkuid: int) -> int | None:
        request = QgsFeatureRequest().setFilterExpression(f'"pkuid" = {int(pkuid)}')
        feature = next(layer.getFeatures(request), None)
        return feature.id() if feature is not None else None

    def _on_zoom(self) -> None:
        site_ref = self._site_ref()
        layer = self._layer(site_ref.table) if site_ref else None
        if site_ref is None or layer is None:
            return
        fid = self._fid_of(layer, site_ref.pkuid)
        if fid is not None:
            self.iface.mapCanvas().zoomToFeatureIds(layer, [fid])

    def _sync_map_from_tree(self, ref: NodeRef) -> None:
        if not self.btn_sync_selection.isChecked() or self._syncing or ref.table not in SITE_TABLES.values():
            return
        layer = self._layer(ref.table)
        if layer is None:
            return
        fid = self._fid_of(layer, ref.pkuid)
        if fid is None:
            return
        self._syncing = True
        try:
            layer.selectByIds([fid])
            self.iface.mapCanvas().flashFeatureIds(layer, [fid])
        finally:
            self._syncing = False

    def _on_map_selection_changed(self, table: str, *_args) -> None:
        if self._syncing or not self._active or not self.btn_sync_selection.isChecked():
            return
        layer = self._layer(table)
        if layer is None:
            return
        selected = layer.selectedFeatureIds()
        if len(selected) != 1:
            return
        try:
            pkuid = int(layer.getFeature(selected[0])["pkuid"])
        except (TypeError, ValueError, KeyError):
            return
        self._syncing = True
        try:
            self._select_ref(NodeRef(table, pkuid))
        finally:
            self._syncing = False

    def _on_new_site(self) -> None:
        canvas = self.iface.mapCanvas()
        if self._capture_tool is not None:
            self._end_capture()
            return
        kind = self._current_kind()
        table = SITE_TABLES[kind]
        if self._layer(table) is None:
            self._push(
                Qgis.MessageLevel.Critical,
                self.tr(
                    "Editing layer for table '{}' not found: use 'Replace/repair default MzS Tools project layers'"
                ).format(table),
            )
            return
        if not self._confirm_discard():
            return
        self._previous_map_tool = canvas.mapTool()
        self._capture_table = table
        tool = SiteCaptureTool(canvas, 1 if kind == "puntuale" else 2)
        tool.captured.connect(self._on_site_captured)
        tool.canceled.connect(self._end_capture)
        tool.deactivated.connect(self._on_capture_tool_deactivated)
        self._capture_tool = tool
        canvas.setMapTool(tool)
        if kind == "puntuale":
            hint = self.tr("Click on the map to place the new site (right click or Esc to cancel)")
        else:
            hint = self.tr("Click the two end points of the new line site on the map (right click or Esc to cancel)")
        self._push(Qgis.MessageLevel.Info, hint, 8)

    def _end_capture(self) -> None:
        tool = self._capture_tool
        if tool is None:
            return
        self._capture_tool = None
        canvas = self.iface.mapCanvas()
        previous = self._previous_map_tool
        self._previous_map_tool = None
        if canvas.mapTool() is tool:
            if previous is not None:
                canvas.setMapTool(previous)
            else:
                canvas.unsetMapTool(tool)
        tool.deleteLater()

    def _on_capture_tool_deactivated(self) -> None:
        # another map tool was chosen during the capture: keep it, only drop the capture state
        # (when _end_capture restores the previous tool, the capture state is already cleared)
        tool = self._capture_tool
        if tool is None:
            return
        self._capture_tool = None
        self._capture_table = None
        self._previous_map_tool = None
        tool.deleteLater()

    def _on_site_captured(self, points: list) -> None:
        table = self._capture_table
        self._end_capture()
        layer = self._layer(table) if table else None
        if table is None or layer is None or not points:
            return
        canvas = self.iface.mapCanvas()
        transform = QgsCoordinateTransform(canvas.mapSettings().destinationCrs(), layer.crs(), QgsProject.instance())
        transformed = [transform.transform(point) for point in points]
        if table == SITE_TABLES["puntuale"]:
            geometry = QgsGeometry.fromPointXY(transformed[0])
        else:
            geometry = QgsGeometry.fromPolylineXY(transformed)
        self._writing = True
        try:
            pkuid = self.repo.create_record(table, {}, geometry)
        except LayerEditError as exc:
            self._push(Qgis.MessageLevel.Critical, str(exc), 10)
            return
        finally:
            self._writing = False
        self._reload(select=NodeRef(table, pkuid), refresh_editor=True)
