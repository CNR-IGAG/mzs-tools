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

"""Integration tests for ImportShapefileTask.insert_features: commit, cancel rollback and project settings restore."""

from unittest.mock import MagicMock

import pytest
from qgis.core import Qgis, QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

from mzs_tools.tasks.import_shapefile_task import ImportShapefileTask

GEOMETRY_CHECKS = ["QgsIsValidCheck"]
PROJECT_MODE = Qgis.AvoidIntersectionsMode.AvoidIntersectionsCurrentLayer


def _polygon_layer(name: str) -> QgsVectorLayer:
    return QgsVectorLayer("Polygon?crs=EPSG:32633&field=id_z:integer", name, "memory")


@pytest.fixture
def source_layer():
    layer = _polygon_layer("source")
    features = []
    for i in range(3):
        feature = QgsFeature(layer.fields())
        x = i * 10
        feature.setGeometry(QgsGeometry.fromWkt(f"POLYGON(({x} 0, {x + 5} 0, {x + 5} 5, {x} 5, {x} 0))"))
        feature["id_z"] = i
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    return layer


@pytest.fixture
def dest_layer():
    layer = _polygon_layer("dest")
    layer.geometryOptions().setGeometryChecks(GEOMETRY_CHECKS)
    return layer


@pytest.fixture
def project():
    project = QgsProject()
    project.setAvoidIntersectionsMode(PROJECT_MODE)
    return project


@pytest.fixture
def task(project):
    prj_manager = MagicMock()
    prj_manager.current_project = project
    return ImportShapefileTask({}, "Stab.shp", prj_manager=prj_manager)


def _insert(task, source_layer, dest_layer):
    common_fields = task.attribute_adaptor(dest_layer, source_layer)
    return task.insert_features(source_layer.getFeatures(), dest_layer, common_fields)


def test_insert_features_commits_and_restores_settings(task, project, source_layer, dest_layer):
    assert _insert(task, source_layer, dest_layer) is True

    assert dest_layer.featureCount() == 3
    assert not dest_layer.isEditable()
    assert project.avoidIntersectionsMode() == PROJECT_MODE
    assert dest_layer.geometryOptions().geometryChecks() == GEOMETRY_CHECKS


def test_cancelled_insert_rolls_back_and_restores_settings(task, project, source_layer, dest_layer, monkeypatch):
    # cancelled after two features have been added to the edit buffer
    monkeypatch.setattr(task, "isCanceled", MagicMock(side_effect=[False, False, True]))

    assert _insert(task, source_layer, dest_layer) is False

    # nothing committed: edit() rolled back the inserted features
    assert dest_layer.featureCount() == 0
    assert not dest_layer.isEditable()
    assert project.avoidIntersectionsMode() == PROJECT_MODE
    assert dest_layer.geometryOptions().geometryChecks() == GEOMETRY_CHECKS
