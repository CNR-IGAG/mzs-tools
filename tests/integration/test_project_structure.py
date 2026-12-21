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

"""Integration tests of the project structure check (ProjectStructureChecker via MzSProjectManager)."""

import shutil
from unittest.mock import Mock

import pytest
from qgis.core import (
    QgsEditorWidgetSetup,
    QgsProject,
    QgsProviderRegistry,
    QgsRelation,
    QgsRelationContext,
    QgsVectorLayer,
)

from mzs_tools.core.db_manager import DatabaseError


@pytest.fixture
def project(prj_manager, base_project_path_current):
    """The current-version project, read and managed."""
    QgsProject.instance().read(str(base_project_path_current / "progetto_MS.qgz"))
    prj_manager.init_manager()
    return QgsProject.instance()


def _codes(prj_manager):
    return [(i.check_id, i.code) for i in prj_manager.check_project_structure()]


def _editing_layer(prj_manager, table):
    return prj_manager.current_project.mapLayer(prj_manager.find_layer_by_table_name_role(table, "editing"))


def _version_file(base_project_path_current):
    return base_project_path_current / "progetto" / "versione.txt"


def _repoint(layer, path, table):
    uri = QgsProviderRegistry.instance().encodeUri(layer.providerType(), {"path": str(path), "layerName": table})
    layer.setDataSource(uri, layer.name(), layer.providerType())


def test_clean_project(prj_manager, project):
    assert _codes(prj_manager) == []


def test_version_empty(prj_manager, project, base_project_path_current):
    _version_file(base_project_path_current).write_text("")
    assert _codes(prj_manager) == [("PRJ_VERSION", "version_empty")]
    assert prj_manager.project_version is None
    assert prj_manager.project_updateable is False


def test_version_file_missing(prj_manager, project, base_project_path_current):
    _version_file(base_project_path_current).unlink()
    assert _codes(prj_manager) == [("PRJ_VERSION", "version_file_unreadable")]


def test_version_newer(prj_manager, project, base_project_path_current):
    _version_file(base_project_path_current).write_text("99.0.0")
    assert _codes(prj_manager) == [("PRJ_VERSION", "version_newer")]
    assert prj_manager.project_updateable is False


def test_version_invalid(prj_manager, project, base_project_path_current):
    _version_file(base_project_path_current).write_text("abc")
    assert _codes(prj_manager) == [("PRJ_VERSION", "version_invalid")]


def test_db_unreadable(prj_manager, project, monkeypatch):
    monkeypatch.setattr(prj_manager, "get_project_comuni_data", Mock(side_effect=DatabaseError("boom")))
    assert ("PRJ_DB", "db_unreadable") in _codes(prj_manager)


def test_comune_missing(prj_manager, project):
    prj_manager.db.execute_update("DELETE FROM comune_progetto")
    assert ("PRJ_DB", "comune_missing") in _codes(prj_manager)


def test_table_missing(prj_manager, project):
    prj_manager.db.execute_update("DROP VIEW vw_amb")
    issues = prj_manager.check_project_structure()
    missing = [i for i in issues if (i.check_id, i.code) == ("PRJ_DB", "table_missing")]
    assert len(missing) == 1
    assert "vw_amb" in missing[0].message


def test_layer_duplicated(prj_manager, project):
    layer = _editing_layer(prj_manager, "vw_amb")
    dup = QgsVectorLayer(layer.source(), "dup", layer.providerType())
    dup.setCustomProperty("mzs_tools/layer_role", "editing")
    # no event processing: the deferred removal of duplicated layers must not run
    project.addMapLayer(dup)
    assert ("PRJ_LAYERS", "layer_duplicated") in _codes(prj_manager)


def test_layer_invalid(prj_manager, project, tmp_path):
    layer = _editing_layer(prj_manager, "vw_amb")
    _repoint(layer, tmp_path / "missing.sqlite", "vw_amb")
    assert ("PRJ_LAYERS", "layer_invalid") in _codes(prj_manager)


def test_layer_wrong_db(prj_manager, project, tmp_path):
    layer = _editing_layer(prj_manager, "vw_amb")
    other = tmp_path / "other.sqlite"
    shutil.copy(prj_manager.db_path, other)
    _repoint(layer, other, "vw_amb")
    assert ("PRJ_LAYERS", "layer_wrong_db") in _codes(prj_manager)


def test_relation_missing(prj_manager, project):
    project.relationManager().removeRelation("siti_indagini_puntuali")
    assert _codes(prj_manager) == [("PRJ_RELATIONS", "relation_missing")]


def test_relation_wrong_fields(prj_manager, project):
    manager = project.relationManager()
    old = manager.relation("siti_indagini_puntuali")
    manager.removeRelation("siti_indagini_puntuali")
    rel = QgsRelation(QgsRelationContext(project))
    rel.setId("siti_indagini_puntuali")
    rel.setName("siti_indagini_puntuali")
    rel.setReferencedLayer(old.referencedLayerId())
    rel.setReferencingLayer(old.referencingLayerId())
    rel.addFieldPair("id_spu", "pkuid")
    manager.addRelation(rel)
    assert _codes(prj_manager) == [("PRJ_RELATIONS", "relation_wrong_fields")]


def test_value_relation_broken(prj_manager, project):
    layer = _editing_layer(prj_manager, "indagini_puntuali")
    layer.setEditorWidgetSetup(layer.fields().indexOf("classe_ind"), QgsEditorWidgetSetup("TextEdit", {}))
    assert _codes(prj_manager) == [("PRJ_LAYERS", "value_relation_broken")]


def test_updateable_project_skips_layers_and_relations(prj_manager, project, base_project_path_current):
    _version_file(base_project_path_current).write_text("2.0.0")
    project.removeMapLayer(_editing_layer(prj_manager, "sito_puntuale").id())
    issues = prj_manager.check_project_structure()
    assert prj_manager.project_updateable is True
    assert not [i for i in issues if i.check_id in ("PRJ_LAYERS", "PRJ_RELATIONS")]
