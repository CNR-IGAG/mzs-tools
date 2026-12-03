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

import traceback
from datetime import datetime
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsProject,
    QgsRendererCategory,
    QgsVectorLayer,
)
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import QDialog, QFileDialog, QMessageBox
from qgis.utils import iface

from ..core.mzs_project_manager import MzSProjectManager
from ..core.polygon_cleaner import (
    CLEANABLE_TABLES,
    COVERAGE_TOOLS_AVAILABLE,
    STAB_INSTAB_TABLES,
    CleanerParams,
    build_edits,
    change_areas,
    format_summary,
    restore_tables_from_backup,
    topologically_equal,
    write_table_edits,
)
from ..plugin_utils.logging import MzSToolsLogger
from ..plugin_utils.qt_compat import QVariantCompat
from ..tasks.clean_polygons_task import CleanPolygonsTask

FORM_CLASS, _ = uic.loadUiType(Path(__file__).parent / f"{Path(__file__).stem}.ui")

CHANGE_COLORS = {"added": "#33a02c", "removed": "#e31a1c", "deleted": "#636363"}


class DlgCleanPolygons(QDialog, FORM_CLASS):
    """Non-modal dialog for the topological cleanup of the polygon layers (Stab + Instab pairs, Geotec) of the open project."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setupUi(self)
        self.iface = iface

        self.log = MzSToolsLogger.log
        self.prj_manager = MzSProjectManager.instance()

        self.task: CleanPolygonsTask | None = None
        self.tables: tuple[str, ...] | None = None
        self.originals: dict[str, dict[int, QgsGeometry]] = {}
        self.attributes: dict[str, dict[int, list]] = {}
        self.edits: dict[str, tuple[dict[int, QgsGeometry], list[int]]] | None = None
        self.preview_layer_ids: list[str] = []
        # "Changed areas" layer of the preview not applied yet (kept in the project once the changes are applied)
        self._changes_layer_id: str | None = None
        # copies of the fields, CRS and renderer of the cleaned layers, taken when the cleanup starts
        self._templates: dict[str, tuple] = {}

        if not COVERAGE_TOOLS_AVAILABLE:
            self.spin_simplify_tolerance.setEnabled(False)
            self.lbl_simplify_unavailable.setText(self.tr("Requires QGIS 3.36 or later with GEOS 3.12 or later"))
            self.lbl_simplify_unavailable.setVisible(True)

        self._populate_combos()
        self.cmb_layers.currentIndexChanged.connect(self._update_priority_enabled)
        self.cmb_layers.currentIndexChanged.connect(self._invalidate_result)
        self.cmb_priority.currentIndexChanged.connect(self._invalidate_result)
        self.cmb_overlap_rule.currentIndexChanged.connect(self._invalidate_result)
        for spin in (self.spin_min_area, self.spin_max_gap_area, self.spin_simplify_tolerance):
            spin.valueChanged.connect(self._invalidate_result)
        self.chk_delete_isolated.toggled.connect(self._invalidate_result)

        self.button_box.rejected.connect(self.close)
        self.btn_run.clicked.connect(self.run_cleanup)
        self.btn_apply.clicked.connect(self.apply_changes)
        self.btn_restore.clicked.connect(self.restore_backup)

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)

    def _populate_combos(self):
        single_labels = {
            "stab_l1": self.tr("Stab, level 1 only (stab_l1)"),
            "instab_l1": self.tr("Instab, level 1 only (instab_l1)"),
            "stab_l23": self.tr("Stab, levels 2-3 only (stab_l23)"),
            "instab_l23": self.tr("Instab, levels 2-3 only (instab_l23)"),
            "geotec": self.tr("Geotec units only (geotec)"),
        }
        pair_labels = (
            self.tr("Stab + Instab, level 1 (stab_l1, instab_l1)"),
            self.tr("Stab + Instab, levels 2-3 (stab_l23, instab_l23)"),
        )
        for tables, label in zip(STAB_INSTAB_TABLES, pair_labels, strict=True):
            self.cmb_layers.addItem(label, tables)
        for table, label in single_labels.items():
            if table in CLEANABLE_TABLES:
                self.cmb_layers.addItem(label, (table,))

        self.cmb_overlap_rule.addItem(self.tr("Smaller polygon prevails"), True)
        self.cmb_overlap_rule.addItem(self.tr("Larger polygon prevails"), False)
        self._update_priority_enabled()

    def _update_priority_enabled(self, *_args):
        # the layer priority only applies to a Stab + Instab pair
        enabled = len(self._selected_tables()) == 2
        self.lbl_priority.setEnabled(enabled)
        self.cmb_priority.setEnabled(enabled)

    # state ---------------------------------------------------------------------

    def _invalidate_result(self, *_args):
        self.edits = None
        self.btn_apply.setEnabled(False)
        self.txt_summary.clear()

    def _set_running(self, running: bool):
        self.group_layers.setEnabled(not running)
        self.group_params.setEnabled(not running)
        self.btn_run.setEnabled(not running)
        self.btn_restore.setEnabled(not running)
        self.progress_bar.setVisible(running)
        if running:
            self.progress_bar.setValue(0)

    def _cancel_task(self):
        if self.task is not None:
            self.task.cancel()

    def closeEvent(self, event):
        self._cancel_task()
        super().closeEvent(event)

    def reject(self):
        self._cancel_task()
        super().reject()

    # layers --------------------------------------------------------------------

    def _selected_tables(self) -> tuple[str, ...]:
        return tuple(self.cmb_layers.currentData())

    def _layers(self) -> tuple[QgsVectorLayer, ...] | None:
        """Return the project layers of the selected tables, or None after warning the user."""
        layers = []
        for table in self._selected_tables():
            layer_id = self.prj_manager.find_layer_by_table_name_role(table, "editing")
            layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
            if not isinstance(layer, QgsVectorLayer):
                self._warn(self.tr("Layer {} not found in the project.").format(table))
                return None
            if layer.isEditable():
                self._warn(
                    self.tr("Stop editing layer {} (save or discard the changes) before running the cleanup.").format(
                        table
                    )
                )
                return None
            if layer.subsetString():
                self._warn(self.tr("Remove the filter from layer {} before running the cleanup.").format(table))
                return None
            layers.append(layer)
        return tuple(layers)

    @staticmethod
    def _read(layer: QgsVectorLayer) -> tuple[dict[int, QgsGeometry], dict[int, list]]:
        geoms: dict[int, QgsGeometry] = {}
        attrs: dict[int, list] = {}
        for f in layer.getFeatures():
            pkuid = f["pkuid"]
            geoms[pkuid] = QgsGeometry(f.geometry())
            attrs[pkuid] = f.attributes()
        return geoms, attrs

    # messages ------------------------------------------------------------------

    def _title(self) -> str:
        return self.tr("MzS Tools - Clean polygon topology")

    def _warn(self, message: str):
        QMessageBox.warning(self, self._title(), message)

    def _critical(self, message: str):
        QMessageBox.critical(self, self._title(), message)

    def _ask(self, message: str) -> bool:
        return QMessageBox.question(self, self._title(), message) == QMessageBox.StandardButton.Yes

    def _backup(self):
        """Back up the project database; return the backup path, or None after informing the user."""
        try:
            backup_path = self.prj_manager.backup_database()
        except Exception as e:
            self.log(f"Database backup failed: {e}", log_level=2)
            backup_path = None
        if backup_path is None:
            self._critical(self.tr("Database backup failed: the changes were not applied."))
        return backup_path

    # run -----------------------------------------------------------------------

    def run_cleanup(self):
        layers = self._layers()
        if layers is None:
            return
        self._invalidate_result()
        self._remove_preview_layers(include_changes=True)

        tables = self._selected_tables()
        self.tables = tables
        self.originals = {}
        self.attributes = {}
        self._templates = {}
        for table, layer in zip(tables, layers, strict=True):
            self.originals[table], self.attributes[table] = self._read(layer)
            self._templates[table] = (layer.fields(), layer.crs().authid(), layer.renderer().clone())

        priority_layer = None
        if len(tables) == 2:
            priority_layer = tables[0] if self.cmb_priority.currentIndex() == 0 else tables[1]
        params = CleanerParams(
            priority_layer=priority_layer,
            smaller_prevails=self.cmb_overlap_rule.currentData(),
            min_area=self.spin_min_area.value(),
            delete_isolated=self.chk_delete_isolated.isChecked(),
            max_gap_area=self.spin_max_gap_area.value(),
            simplify_tolerance=self.spin_simplify_tolerance.value() if COVERAGE_TOOLS_AVAILABLE else 0.0,
        )
        task = CleanPolygonsTask({table: list(self.originals[table].items()) for table in tables}, params)
        task.taskCompleted.connect(self._on_task_completed)
        task.taskTerminated.connect(self._on_task_terminated)
        task.progressChanged.connect(lambda progress: self.progress_bar.setValue(int(progress)))
        self.task = task

        self._set_running(True)
        QgsApplication.taskManager().addTask(task)

    def _on_task_completed(self):
        task, self.task = self.task, None
        result = task.result
        self._set_running(False)

        edits = {table: build_edits(self.originals[table], result, table) for table in self.tables}
        lines = [format_summary(result.stats)]
        for table, (updates, deletes) in edits.items():
            lines.append(
                self.tr("{0}: {1} features to modify, {2} to delete").format(table, len(updates), len(deletes))
            )

        if all(not updates and not deletes for updates, deletes in edits.values()):
            lines.append(self.tr("No changes needed."))
            self.txt_summary.setPlainText("\n".join(lines))
            self.edits = None
            return

        self.edits = edits
        self.txt_summary.setPlainText("\n".join(lines))
        self._load_preview(result, edits)
        self.btn_apply.setEnabled(True)

    def _on_task_terminated(self):
        task, self.task = self.task, None
        self._set_running(False)
        exception = task.exception
        if exception is not None:
            self._critical(self.tr("Polygon topology cleanup failed:") + f" {exception}")
            self.log(
                "Polygon topology cleanup failed: " + "".join(traceback.format_exception(exception)),
                log_level=2,
            )

    # preview -------------------------------------------------------------------

    def _remove_preview_layers(self, include_changes: bool = False):
        project = QgsProject.instance()
        root = project.layerTreeRoot()
        layer_ids = list(self.preview_layer_ids)
        if include_changes and self._changes_layer_id:
            layer_ids.append(self._changes_layer_id)
        self._changes_layer_id = None
        layer_ids = [lid for lid in layer_ids if project.mapLayer(lid) is not None]
        groups = []
        for layer_id in layer_ids:
            tree_layer = root.findLayer(layer_id)
            if tree_layer is not None and tree_layer.parent() is not root and tree_layer.parent() not in groups:
                groups.append(tree_layer.parent())
        project.removeMapLayers(layer_ids)
        for group in groups:
            if not group.children():
                group.parent().removeChildNode(group)
        self.preview_layer_ids = []

    def _load_preview(self, result, edits):
        project = QgsProject.instance()
        tables_label = ", ".join(self.tables)
        group_name = (
            self.tr("Polygon topology cleanup preview") + f" ({tables_label}, {datetime.now().strftime('%H:%M:%S')})"
        )
        group = project.layerTreeRoot().insertGroup(0, group_name)

        cleaned = self.tr("cleaned")
        for table in self.tables:
            fields, authid, renderer = self._templates[table]
            layer = QgsVectorLayer(f"MultiPolygon?crs={authid}", f"{table} ({cleaned})", "memory")
            layer.dataProvider().addAttributes(fields.toList())
            layer.updateFields()
            features = []
            for (kind, pkuid), geom in result.geometries.items():
                if kind != table:
                    continue
                feature = QgsFeature(layer.fields())
                feature.setAttributes(self.attributes[table][pkuid])
                feature.setGeometry(geom)
                features.append(feature)
            layer.dataProvider().addFeatures(features)
            layer.setRenderer(renderer.clone())
            project.addMapLayer(layer, False)
            group.addLayer(layer)
            self.preview_layer_ids.append(layer.id())

        changes_layer = QgsVectorLayer(
            f"MultiPolygon?crs={self._templates[self.tables[0]][1]}", self.tr("Changed areas"), "memory"
        )
        changes_layer.dataProvider().addAttributes(
            [
                QgsField("layer", QVariantCompat.String),
                QgsField("pkuid", QVariantCompat.Int),
                QgsField("change", QVariantCompat.String),
                QgsField("area", QVariantCompat.Double),
            ]
        )
        changes_layer.updateFields()
        features = []
        for table, (updates, deletes) in edits.items():
            for pkuid, change, geom in change_areas(self.originals[table], updates, deletes):
                feature = QgsFeature(changes_layer.fields())
                feature.setAttributes([table, pkuid, change, geom.area()])
                feature.setGeometry(geom)
                features.append(feature)
        changes_layer.dataProvider().addFeatures(features)
        labels = {"added": self.tr("added"), "removed": self.tr("removed"), "deleted": self.tr("deleted")}
        categories = []
        for value, color in CHANGE_COLORS.items():
            symbol = QgsFillSymbol.createSimple({"color": color, "outline_color": color})
            symbol.setOpacity(0.6)
            categories.append(QgsRendererCategory(value, symbol, labels[value]))
        changes_layer.setRenderer(QgsCategorizedSymbolRenderer("change", categories))
        project.addMapLayer(changes_layer, False)
        group.addLayer(changes_layer)
        self._changes_layer_id = changes_layer.id()

    # apply ---------------------------------------------------------------------

    def _layers_unchanged(self, layers) -> bool:
        """Check that the layers still hold the features that were cleaned."""
        for table, layer in zip(self.tables, layers, strict=True):
            geoms, _attrs = self._read(layer)
            originals = self.originals[table]
            if geoms.keys() != originals.keys():
                return False
            for pkuid, geom in geoms.items():
                original = originals[pkuid]
                if geom.isNull() or original.isNull():
                    if geom.isNull() != original.isNull():
                        return False
                elif not topologically_equal(geom, original):
                    return False
        return True

    def apply_changes(self):
        if self.edits is None or self.tables is None:
            return
        layers = self._layers()
        if layers is None:
            return
        if not self._layers_unchanged(layers):
            self._warn(self.tr("The layers changed after the preview: run the cleanup again."))
            self._invalidate_result()
            return
        if not self._ask(
            self.tr("Apply the changes to {0}? A backup copy of the database is created first.").format(
                ", ".join(self.tables)
            )
        ):
            return
        backup_path = self._backup()
        if backup_path is None:
            return
        try:
            write_table_edits(self.prj_manager.db, self.edits)
        except Exception as e:
            self.log(f"Error writing the polygon cleanup changes: {e}", log_level=2)
            self._critical(self.tr("Error writing the changes, the database was not modified:") + f" {e}")
            return

        self._remove_preview_layers()
        self.iface.mapCanvas().refreshAllLayers()
        self._invalidate_result()
        self.log(
            self.tr("Polygon topology cleanup applied. Database backup:") + f" {backup_path}",
            log_level=3,
            push=True,
            duration=10,
        )

    # restore -------------------------------------------------------------------

    def restore_backup(self):
        if self._layers() is None:
            return
        tables = self._selected_tables()
        path, _filter = QFileDialog.getOpenFileName(
            self, self.tr("Select a database backup"), str(self.prj_manager.project_path / "db"), "SQLite (*.sqlite)"
        )
        if not path:
            return
        if Path(path).resolve() == self.prj_manager.db_path.resolve():
            self._warn(self.tr("Select a backup file, not the project database."))
            return
        if not self._ask(
            self.tr(
                "Replace all the features of {0} with those in {1}? A backup copy of the current database is created first."
            ).format(", ".join(tables), Path(path).name)
        ):
            return
        if self._backup() is None:
            return
        try:
            counts = restore_tables_from_backup(self.prj_manager.db, Path(path), tables)
        except Exception as e:
            self.log(f"Error restoring the polygon tables: {e}", log_level=2)
            self._critical(self.tr("Error restoring the tables, the database was not modified:") + f" {e}")
            return

        self.iface.mapCanvas().refreshAllLayers()
        self._invalidate_result()
        self.log(
            self.tr("Restored from {0}: {1}").format(
                Path(path).name, ", ".join(f"{table} ({n})" for table, n in counts.items())
            ),
            log_level=3,
            push=True,
        )
