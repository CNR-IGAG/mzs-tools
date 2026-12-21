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

"""End-to-end tests of the MS3 survey planning tool on the Accumoli sample project.

Expected values were computed by running the reference implementation of the algorithms on the same database.
"""

import sqlite3
from pathlib import Path

import pytest
from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsLayerTreeGroup,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)

from mzs_tools.core.ms3_planning.model import (
    AUTO_GPKG_NAME_RE,
    PARAMS_TABLE,
    TABLES,
    PlanningArea,
    PlanningOutputOptions,
    PlanningParams,
)
from mzs_tools.core.ms3_planning.planning import run_planning
from mzs_tools.core.ms3_planning.project_layers import style_and_save
from mzs_tools.core.ms3_planning.reader import read_crs, read_planning_input


@pytest.fixture
def opened_project(prj_manager, base_project_path_current_imported) -> Path:
    """Open the imported sample project, initialize the project manager and return the project path."""
    QgsProject.instance().read(str(base_project_path_current_imported / "progetto_MS.qgz"))
    prj_manager.init_manager()
    assert prj_manager.is_mzs_project is True
    return base_project_path_current_imported


@pytest.fixture
def bbox(prj_manager, opened_project) -> QgsRectangle:
    data = read_planning_input(prj_manager.db, "l1")
    rect = QgsRectangle()
    rect.setNull()
    for zone in data.stab_zones + data.instab_zones:
        rect.combineExtentWith(zone.geom.boundingBox())
    return rect


@pytest.fixture
def area(bbox) -> PlanningArea:
    return PlanningArea(QgsGeometry.fromRect(bbox), "bbox", "test")


@pytest.fixture
def area_layer(prj_manager, bbox) -> QgsVectorLayer:
    crs = read_crs(prj_manager.db).authid()
    layer = QgsVectorLayer(f"Polygon?crs={crs}", "Area di studio MS3", "memory")
    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromRect(bbox))
    layer.dataProvider().addFeatures([feature])
    QgsProject.instance().addMapLayer(layer)
    return layer


def _plan(prj_manager, area, tmp_path, **params):
    output = PlanningOutputOptions(tmp_path / "plan.gpkg")
    return run_planning(prj_manager.db, area, PlanningParams(**params), output)


def test_default_params(prj_manager, area, tmp_path):
    result = _plan(prj_manager, area, tmp_path)

    assert len(result.point_surveys) == 11
    assert len(result.line_surveys) == 4
    surveys = {s.survey.survey_id: s for s in result.point_surveys}
    assert surveys["057001P1SS1"].tipo_z == "2006"
    assert surveys["057001P1SS1"].zone == "STAB"
    assert surveys["057001P1SS1"].quality == 3
    assert surveys["057001P240HVSR289"].quality == 1

    assert sum(p.pc_type == "1" for p in result.pc1) == 72
    assert sum(p.pc_type == "3" for p in result.pc1) == 2
    assert len(result.pc1) == 74
    assert len(result.pc2) == 288
    assert all(p.pc_type == "2" for p in result.pc2)

    assert all(a.total == 0 for a in result.assoc1 + result.assoc2)
    assert result.report_mops == []
    assert [z.value for z in result.zones_stab] == ["2002", "2003", "2006", "2007"]
    assert all(z.total == 0 for z in result.zones_stab)
    assert len(result.zones_instab) == 4
    assert all(z.total == 0 for z in result.zones_instab)


def test_no_quality_filter_outputs(prj_manager, area, tmp_path):
    result = _plan(prj_manager, area, tmp_path, filter_quality=False)

    rows = {r.value: r for r in result.report_mops}
    assert list(rows) == ["2006", "2007"]
    assert rows["2006"].counts["DH"] == 1
    assert rows["2006"].counts["SS"] == 2
    assert rows["2006"].total == 3
    assert ",".join(rows["2006"].survey_ids) == "057001P1SS1,057001P237DH286,057001P237SS285"
    assert rows["2007"].counts["MASW"] == 1
    assert rows["2007"].total == 1
    assert rows["2007"].survey_ids == ("057001L2MASW2",)

    gpkg = result.gpkg_path
    assert gpkg == tmp_path / "plan.gpkg"
    with sqlite3.connect(gpkg) as conn:
        names = {r[0] for r in conn.execute("SELECT table_name FROM gpkg_contents")}
    assert set(TABLES) | {PARAMS_TABLE} <= names

    report = tmp_path / "plan_report.html"
    assert result.report_path == report
    html = report.read_text(encoding="utf-8")
    assert "id='module4'" in html
    assert "057001P1SS1" in html

    layers = style_and_save(gpkg, result.tables_written, result.types, result.style_field, True)
    assert set(layers) == set(TABLES)
    with sqlite3.connect(gpkg) as conn:
        styles = conn.execute(
            "SELECT f_table_name, styleName, useAsDefault FROM layer_styles WHERE f_table_name IN (?, ?)",
            ("pc_associati_tipo1", "zone_stabili_report"),
        ).fetchall()
    assoc = {name: default for table, name, default in styles if table == "pc_associati_tipo1"}
    # pc_associati_* have no nTOT field: one style per n<type> field, nS is the default
    assert {"nS", "nDH", "nSS", "nMASW"} <= set(assoc)
    assert [name for name, default in assoc.items() if default] == ["nS"]
    zones = {name: default for table, name, default in styles if table == "zone_stabili_report"}
    assert {"nS", "nTOT"} <= set(zones)
    assert [name for name, default in zones.items() if default] == ["nS"]


def test_dialog(prj_manager, opened_project, area_layer, qgis_iface, wait_tasks_done):
    from mzs_tools.gui.dlg_ms3_planning import DlgMS3Planning

    dlg = DlgMS3Planning(None)
    dlg.refresh()
    assert dlg.cmb_area.currentLayer() == area_layer

    codes = [dlg.table_types.item(row, 2).text() for row in range(dlg.table_types.rowCount())]
    assert sorted(codes) == sorted(["DH", "DN", "DP", "DS", "HVSR", "RGM", "S", "SPT", "SS", "MASW"])
    assert sorted(dlg._checked_types(0)) == ["DH", "MASW", "S", "SS"]
    assert dlg._checked_types(1) == ["HVSR"]

    first_gpkg = dlg.file_gpkg.filePath()
    dlg.chk_filter_quality.setChecked(False)
    dlg.chk_open_report.setChecked(False)
    dlg.run_planning_task()
    assert dlg.task is not None
    wait_tasks_done(lambda: dlg.task is None)

    groups = [g for g in QgsProject.instance().layerTreeRoot().children() if isinstance(g, QgsLayerTreeGroup)]
    group = next(g for g in groups if g.name() == "MS3 – Accumoli")
    assert len(group.findLayers()) == 10
    gpkg = Path(first_gpkg)
    assert gpkg.is_file()
    assert AUTO_GPKG_NAME_RE.match(gpkg.name)
    assert dlg.file_gpkg.filePath() != first_gpkg
    dlg.close()


def test_processing_algorithm(mzs_provider, base_project_path_current_imported, area_layer, tmp_path):
    alg = QgsApplication.processingRegistry().createAlgorithmById("mzs_tools:ms3_survey_planning")
    assert alg is not None
    params = {
        "INPUT": str(base_project_path_current_imported / "progetto_MS.qgz"),
        "AREA": area_layer,
        "FILTER_QUALITY": False,
        "OUTPUT": str(tmp_path / "out.gpkg"),
    }
    results, ok = alg.run(params, QgsProcessingContext(), QgsProcessingFeedback(), catchExceptions=False)

    assert ok
    assert results["PC1"] == 74
    assert results["PC2"] == 288
    assert Path(results["OUTPUT"]).is_file()
    assert Path(results["REPORT"]).is_file()
