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

"""End-to-end tests of the polygon topology cleanup dialog on the sample project."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from qgis.core import QgsProject
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from mzs_tools.core.polygon_cleaner import COVERAGE_TOOLS_AVAILABLE
from mzs_tools.gui.dlg_clean_polygons import DlgCleanPolygons
from mzs_tools.gui.project_dashboard.geometry_checks import find_overlaps

DUPLICATE_SQL = (
    "INSERT INTO instab_l1 (geom) SELECT geom FROM stab_l1 WHERE pkuid = (SELECT {agg}(pkuid) FROM stab_l1)"
)


@pytest.fixture
def opened_project(prj_manager, base_project_path_current_imported, qgis_iface) -> Path:
    QgsProject.instance().read(str(base_project_path_current_imported / "progetto_MS.qgz"))
    prj_manager.init_manager()
    assert prj_manager.is_mzs_project is True
    return base_project_path_current_imported


@pytest.fixture
def dialog(opened_project, prj_manager, qgis_iface, qtbot):
    dlg = DlgCleanPolygons()
    dlg.iface = qgis_iface
    qtbot.addWidget(dlg)
    yield dlg
    dlg.close()


def _backups(project_path: Path) -> list[Path]:
    return sorted((project_path / "db").glob("indagini_backup_v*_*_*_*_*_*_*.sqlite"))


def _pkuids(prj_manager, table: str) -> set[int]:
    return {row[0] for row in prj_manager.db.execute_query(f"SELECT pkuid FROM {table}", fetch_mode="all")}


def _layer_geoms(prj_manager, table: str) -> list[tuple[int, object]]:
    layer = QgsProject.instance().mapLayer(prj_manager.find_layer_by_table_name_role(table, "editing"))
    return [(f["pkuid"], f.geometry()) for f in layer.getFeatures()]


def _select_tables(dialog, *tables: str):
    for index in range(dialog.cmb_layers.count()):
        if tuple(dialog.cmb_layers.itemData(index)) == tables:
            dialog.cmb_layers.setCurrentIndex(index)
            return
    raise AssertionError(f"No item for {tables}")


def _run(dialog, wait_tasks_done):
    dialog.btn_run.click()
    wait_tasks_done(lambda: dialog.btn_apply.isEnabled())


def _preview_group(dialog):
    groups = [
        g for g in QgsProject.instance().layerTreeRoot().children() if g.name().startswith("Polygon topology cleanup")
    ]
    assert len(groups) == 1
    return groups[0]


def test_dialog_layer_selection(dialog):
    items = [tuple(dialog.cmb_layers.itemData(i)) for i in range(dialog.cmb_layers.count())]
    assert items == [
        ("stab_l1", "instab_l1"),
        ("stab_l23", "instab_l23"),
        ("stab_l1",),
        ("instab_l1",),
        ("stab_l23",),
        ("instab_l23",),
        ("geotec",),
    ]
    # default: the level 1 pair, with layer priority
    assert dialog._selected_tables() == ("stab_l1", "instab_l1")
    assert dialog.cmb_priority.isEnabled() is True
    assert dialog.cmb_overlap_rule.currentData() is True

    _select_tables(dialog, "geotec")
    assert dialog.cmb_priority.isEnabled() is False
    _select_tables(dialog, "stab_l23", "instab_l23")
    assert dialog.cmb_priority.isEnabled() is True


def test_dialog_cleanup_apply_stale_guard_and_restore(
    dialog, opened_project, prj_manager, monkeypatch, wait_tasks_done
):
    # 1. a duplicate of the first stab_l1 feature in instab_l1
    duplicate_pk = prj_manager.db.execute_update(DUPLICATE_SQL.format(agg="min"))
    assert duplicate_pk in _pkuids(prj_manager, "instab_l1")
    assert not _backups(opened_project)

    # 2. run: the task completes and the apply button is enabled
    assert dialog.btn_apply.isEnabled() is False
    _run(dialog, wait_tasks_done)
    assert dialog.btn_run.isEnabled() is True
    assert dialog.progress_bar.isHidden()
    assert "instab_l1: " in dialog.txt_summary.toPlainText()
    expected_coverage = "Valid coverage: yes" if COVERAGE_TOOLS_AVAILABLE else "Valid coverage: not checked"
    assert expected_coverage in dialog.txt_summary.toPlainText()
    assert dialog.edits is not None
    assert duplicate_pk in dialog.edits["instab_l1"][1]
    group = _preview_group(dialog)
    assert {layer.layer().name() for layer in group.findLayers()} == {
        "stab_l1 (cleaned)",
        "instab_l1 (cleaned)",
        "Changed areas",
    }
    assert len(dialog.preview_layer_ids) == 2

    # changing an input invalidates the result
    dialog.spin_min_area.setValue(11.0)
    assert dialog.btn_apply.isEnabled() is False
    assert dialog.edits is None
    assert dialog.txt_summary.toPlainText() == ""
    _run(dialog, wait_tasks_done)

    # 3-4. apply
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    dialog.btn_apply.click()

    backups = _backups(opened_project)
    assert len(backups) == 1
    assert duplicate_pk not in _pkuids(prj_manager, "instab_l1")
    assert (
        find_overlaps(
            [(pk, g) for pk, g in _layer_geoms(prj_manager, "stab_l1")],
            [(pk, g) for pk, g in _layer_geoms(prj_manager, "instab_l1")],
        )
        == []
    )

    group = _preview_group(dialog)
    assert [layer.layer().name() for layer in group.findLayers()] == ["Changed areas"]
    changes = group.findLayers()[0].layer()
    assert [f["change"] for f in changes.getFeatures() if f["pkuid"] == duplicate_pk] == ["deleted"]
    assert dialog.preview_layer_ids == []
    assert dialog.btn_apply.isEnabled() is False

    # 5. stale guard: the layers change after the preview
    prj_manager.db.execute_update(DUPLICATE_SQL.format(agg="max"))
    _run(dialog, wait_tasks_done)
    prj_manager.db.execute_update(
        "UPDATE stab_l1 SET geom = ST_Translate(geom, 1, 0, 0) WHERE pkuid = (SELECT max(pkuid) FROM stab_l1)"
    )
    state_before = (
        prj_manager.db.execute_query("SELECT pkuid, ST_AsText(geom) FROM stab_l1 ORDER BY pkuid", fetch_mode="all"),
        prj_manager.db.execute_query("SELECT pkuid, ST_AsText(geom) FROM instab_l1 ORDER BY pkuid", fetch_mode="all"),
    )
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[2]))
    dialog.btn_apply.click()

    assert len(warnings) == 1
    assert "run the cleanup again" in warnings[0]
    assert dialog.btn_apply.isEnabled() is False
    assert dialog.edits is None
    assert len(_backups(opened_project)) == 1
    state_after = (
        prj_manager.db.execute_query("SELECT pkuid, ST_AsText(geom) FROM stab_l1 ORDER BY pkuid", fetch_mode="all"),
        prj_manager.db.execute_query("SELECT pkuid, ST_AsText(geom) FROM instab_l1 ORDER BY pkuid", fetch_mode="all"),
    )
    assert state_after == state_before

    # 6. restore from the backup made by the first apply
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(backups[0]), ""))
    dialog.btn_restore.click()

    assert duplicate_pk in _pkuids(prj_manager, "instab_l1")
    # the current database was backed up before the restore, without overwriting the chosen backup
    new_backups = [p for p in _backups(opened_project) if p != backups[0]]
    assert len(new_backups) == 1
    with closing(sqlite3.connect(new_backups[0])) as con:
        backup_pks = {row[0] for row in con.execute("SELECT pkuid FROM instab_l1")}
    assert duplicate_pk not in backup_pks


def test_dialog_refuses_filtered_and_editing_layers(dialog, opened_project, prj_manager, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[2]))

    layer = QgsProject.instance().mapLayer(prj_manager.find_layer_by_table_name_role("stab_l1", "editing"))
    assert layer.setSubsetString("pkuid > 0")
    dialog.btn_run.click()
    assert len(warnings) == 1
    assert "stab_l1" in warnings[0]
    assert dialog.task is None
    layer.setSubsetString("")

    layer = QgsProject.instance().mapLayer(prj_manager.find_layer_by_table_name_role("instab_l1", "editing"))
    assert layer.startEditing()
    dialog.btn_run.click()
    assert len(warnings) == 2
    assert "instab_l1" in warnings[1]
    assert dialog.task is None
    layer.rollBack()


def test_dialog_cleanup_is_idempotent(dialog, opened_project, prj_manager, monkeypatch, wait_tasks_done):
    prj_manager.db.execute_update(DUPLICATE_SQL.format(agg="min"))
    _run(dialog, wait_tasks_done)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    dialog.btn_apply.click()
    assert dialog.btn_apply.isEnabled() is False

    dialog.btn_run.click()
    wait_tasks_done(lambda: "No changes needed." in dialog.txt_summary.toPlainText())
    assert dialog.edits is None
    assert dialog.btn_apply.isEnabled() is False
    assert dialog.btn_run.isEnabled() is True
    assert dialog.preview_layer_ids == []


@pytest.mark.parametrize("smaller_prevails", [True, False])
def test_dialog_single_layer_cleanup(
    dialog, opened_project, prj_manager, monkeypatch, wait_tasks_done, smaller_prevails
):
    duplicate_pk = prj_manager.db.execute_update(
        "INSERT INTO geotec (geom) SELECT geom FROM geotec WHERE pkuid = (SELECT min(pkuid) FROM geotec)"
    )
    geotec_pks = _pkuids(prj_manager, "geotec")
    assert duplicate_pk in geotec_pks
    other_tables = ("stab_l1", "instab_l1", "stab_l23", "instab_l23")
    other_wkt = {
        t: prj_manager.db.execute_query(f"SELECT pkuid, ST_AsText(geom) FROM {t} ORDER BY pkuid", fetch_mode="all")
        for t in other_tables
    }

    _select_tables(dialog, "geotec")
    assert dialog.cmb_priority.isEnabled() is False
    dialog.cmb_overlap_rule.setCurrentIndex(0 if smaller_prevails else 1)
    _run(dialog, wait_tasks_done)

    assert dialog.tables == ("geotec",)
    assert list(dialog.edits) == ["geotec"]
    assert "geotec: " in dialog.txt_summary.toPlainText()
    group = _preview_group(dialog)
    assert "(geotec," in group.name()
    assert {layer.layer().name() for layer in group.findLayers()} == {"geotec (cleaned)", "Changed areas"}
    assert len(dialog.preview_layer_ids) == 1

    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    dialog.btn_apply.click()

    assert len(_backups(opened_project)) == 1
    remaining = _pkuids(prj_manager, "geotec")
    deleted = geotec_pks - remaining
    assert len(deleted) == 1
    assert deleted <= {duplicate_pk, min(geotec_pks)}
    assert find_overlaps(_layer_geoms(prj_manager, "geotec")) == []
    for table, rows in other_wkt.items():
        assert (
            prj_manager.db.execute_query(
                f"SELECT pkuid, ST_AsText(geom) FROM {table} ORDER BY pkuid", fetch_mode="all"
            )
            == rows
        )
    assert dialog.preview_layer_ids == []
