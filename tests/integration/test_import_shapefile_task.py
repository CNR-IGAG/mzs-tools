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


"""Integration tests for ImportShapefileTask on a minimal spatialite database.

The task must leave the destination table untouched when cancelled or failing, reproject shapefiles that are
not in EPSG:32633 and be runnable from a worker thread.
"""

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.utils import spatialite_connect

from mzs_tools.tasks.import_shapefile_task import ImportShapefileTask

SHAPEFILE = "Stab.shp"
TABLE = "stab"


def _write_shapefile(path: Path, wkts: list[str], crs: str | None) -> Path:
    uri = "Polygon?field=id_z:integer&field=tipo:string(20)"
    if crs:
        uri += f"&crs={crs}"
    layer = QgsVectorLayer(uri, "source", "memory")
    features = []
    for i, wkt in enumerate(wkts):
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt(wkt))
        feature["id_z"] = i
        feature["tipo"] = f"zona {i}"
        features.append(feature)
    layer.dataProvider().addFeatures(features)

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "ESRI Shapefile"
    options.fileEncoding = "UTF-8"
    error, message, *_ = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(path), layer.transformContext(), options)
    assert error == QgsVectorFileWriter.WriterError.NoError, message
    if not crs:
        path.with_suffix(".prj").unlink(missing_ok=True)
    return path


def _squares(n: int = 3) -> list[str]:
    """Squares of 10 m side in EPSG:32633 coordinates."""
    return [
        f"POLYGON(({x} 4000000, {x + 10} 4000000, {x + 10} 4000010, {x} 4000010, {x} 4000000))"
        for x in (500000 + i * 20 for i in range(n))
    ]


@pytest.fixture
def db_path(tmp_path) -> Path:
    path = tmp_path / "indagini.sqlite"
    conn = spatialite_connect(str(path))
    conn.execute("SELECT InitSpatialMetaData(1)")
    conn.execute(f"CREATE TABLE {TABLE} (pkuid INTEGER PRIMARY KEY AUTOINCREMENT, id_z INTEGER, tipo TEXT)")
    conn.execute(f"SELECT AddGeometryColumn('{TABLE}', 'geom', 32633, 'MULTIPOLYGON', 'XY')")
    # triggers of the real database must keep working on imported rows
    conn.execute(
        f"CREATE TRIGGER {TABLE}_upper AFTER INSERT ON {TABLE} "
        f"BEGIN UPDATE {TABLE} SET tipo = upper(NEW.tipo) WHERE pkuid = NEW.pkuid; END"
    )
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def project(db_path):
    project = QgsProject()
    layer = QgsVectorLayer(f"dbname='{db_path}' table=\"{TABLE}\" (geom)", TABLE, "spatialite")
    assert layer.isValid()
    layer.setCustomProperty("mzs_tools/layer_role", "editing")
    project.addMapLayer(layer)
    return project


@pytest.fixture
def make_task(tmp_path, project):
    def _make(shapefile_path: Path) -> ImportShapefileTask:
        prj_manager = MagicMock()
        prj_manager.project_path = tmp_path
        prj_manager.current_project = project
        prj_manager.find_layer_by_table_name_role.return_value = project.mapLayersByName(TABLE)[0].id()
        proj_paths = {SHAPEFILE: {"path": shapefile_path, "table": TABLE}}
        return ImportShapefileTask(proj_paths, SHAPEFILE, prj_manager=prj_manager)

    return _make


def _rows(db_path: Path) -> list[tuple]:
    conn = spatialite_connect(str(db_path))
    try:
        return conn.execute(f"SELECT id_z, tipo FROM {TABLE} ORDER BY id_z").fetchall()
    finally:
        conn.close()


def _bounds(db_path: Path) -> list[tuple]:
    conn = spatialite_connect(str(db_path))
    try:
        return conn.execute(
            f"SELECT MbrMinX(geom), MbrMinY(geom), MbrMaxX(geom), MbrMaxY(geom), srid(geom) FROM {TABLE} ORDER BY id_z"
        ).fetchall()
    finally:
        conn.close()


def test_import_writes_all_features_applying_triggers(tmp_path, db_path, make_task):
    shp = _write_shapefile(tmp_path / SHAPEFILE, _squares(3), "EPSG:32633")
    task = make_task(shp)

    assert task.run() is True

    assert task.iterations == 3
    assert _rows(db_path) == [(0, "ZONA 0"), (1, "ZONA 1"), (2, "ZONA 2")]
    # single part polygons end up in the multipolygon table
    assert [b[4] for b in _bounds(db_path)] == [32633] * 3


def test_import_runs_in_worker_thread_without_touching_project_layer(tmp_path, db_path, project, make_task):
    shp = _write_shapefile(tmp_path / SHAPEFILE, _squares(3), "EPSG:32633")
    task = make_task(shp)
    project_layer = project.mapLayersByName(TABLE)[0]
    results = []

    thread = threading.Thread(target=lambda: results.append(task.run()))
    thread.start()
    thread.join(timeout=60)

    assert results == [True]
    assert not project_layer.isEditable()
    assert len(_rows(db_path)) == 3

    # the project layer sees the new rows once the task is finished (main thread)
    task.finished(True)
    assert project_layer.featureCount() == 3


def test_import_reprojects_other_crs_to_32633(tmp_path, db_path, make_task):
    # 0.001 degrees square at the central meridian of zone 33 on the equator
    wkt = "POLYGON((15 0, 15.001 0, 15.001 0.001, 15 0.001, 15 0))"
    shp = _write_shapefile(tmp_path / SHAPEFILE, [wkt], "EPSG:4326")
    task = make_task(shp)

    assert task.run() is True

    min_x, min_y, max_x, max_y, srid = _bounds(db_path)[0]
    assert srid == 32633
    assert min_x == pytest.approx(500000, abs=0.5)
    assert min_y == pytest.approx(0, abs=0.5)
    assert max_x - min_x == pytest.approx(111.3, abs=1)
    assert max_y - min_y == pytest.approx(110.6, abs=1)


def test_import_reprojects_from_projected_crs(tmp_path, db_path, make_task):
    # same place expressed in Monte Mario / Italy zone 2 (EPSG:3004)
    transform = QgsCoordinateTransform(
        QgsCoordinateReferenceSystem("EPSG:32633"),
        QgsCoordinateReferenceSystem("EPSG:3004"),
        QgsProject.instance().transformContext(),
    )
    geometry = QgsGeometry.fromWkt(_squares(1)[0])
    geometry.transform(transform)
    shp = _write_shapefile(tmp_path / SHAPEFILE, [geometry.asWkt()], "EPSG:3004")
    task = make_task(shp)

    assert task.run() is True

    min_x, min_y, max_x, max_y, _ = _bounds(db_path)[0]
    assert min_x == pytest.approx(500000, abs=1)
    assert min_y == pytest.approx(4000000, abs=1)
    assert max_x - min_x == pytest.approx(10, abs=0.1)


def test_import_without_crs_keeps_coordinates_and_warns(tmp_path, db_path, make_task, caplog):
    shp = _write_shapefile(tmp_path / SHAPEFILE, _squares(1), None)
    task = make_task(shp)

    with caplog.at_level("WARNING", logger="mzs_tools.tasks.import_data"):
        assert task.run() is True

    assert _bounds(db_path)[0][:4] == (500000, 4000000, 500010, 4000010)
    assert "no valid CRS" in caplog.text


def test_reprojection_is_reported_in_the_log(tmp_path, db_path, make_task, caplog):
    wkt = "POLYGON((15 0, 15.001 0, 15.001 0.001, 15 0.001, 15 0))"
    task = make_task(_write_shapefile(tmp_path / SHAPEFILE, [wkt], "EPSG:4326"))

    with caplog.at_level("WARNING", logger="mzs_tools.tasks.import_data"):
        task.run()

    assert "reprojected to EPSG:32633" in caplog.text


@pytest.mark.parametrize(
    "cancel_checks",
    [
        pytest.param([False, False, True], id="while-preparing-features"),
        pytest.param([False, False, False, True], id="before-writing"),
    ],
)
def test_cancelled_import_leaves_table_unchanged(tmp_path, db_path, make_task, monkeypatch, cancel_checks):
    conn = spatialite_connect(str(db_path))
    conn.execute(f"INSERT INTO {TABLE} (id_z, tipo) VALUES (99, 'ESISTENTE')")
    conn.commit()
    conn.close()
    task = make_task(_write_shapefile(tmp_path / SHAPEFILE, _squares(3), "EPSG:32633"))
    monkeypatch.setattr(task, "isCanceled", MagicMock(side_effect=cancel_checks))

    assert task.run() is False

    assert task.exception is None
    assert _rows(db_path) == [(99, "ESISTENTE")]


def test_failed_write_rolls_back_all_features(tmp_path, db_path, make_task):
    conn = spatialite_connect(str(db_path))
    conn.execute(
        f"CREATE TRIGGER {TABLE}_refuse BEFORE INSERT ON {TABLE} WHEN NEW.id_z = 2 "
        "BEGIN SELECT RAISE(ABORT, 'refused'); END"
    )
    conn.commit()
    conn.close()
    task = make_task(_write_shapefile(tmp_path / SHAPEFILE, _squares(3), "EPSG:32633"))

    assert task.run() is False

    assert task.exception is not None
    assert _rows(db_path) == []


def test_import_refused_when_destination_layer_is_in_editing_mode(tmp_path, db_path, project, make_task):
    project.mapLayersByName(TABLE)[0].startEditing()
    task = make_task(_write_shapefile(tmp_path / SHAPEFILE, _squares(2), "EPSG:32633"))

    assert task.run() is False

    assert "editing mode" in str(task.exception)
    assert _rows(db_path) == []
