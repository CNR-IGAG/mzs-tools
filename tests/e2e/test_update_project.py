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

import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from pytest_qgis import MockMessageBar
from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtWidgets import QMessageBox

from mzs_tools.__about__ import __base_version__, __version__
from mzs_tools.core.constants import DB_MIGRATION_SCRIPTS, DEFAULT_EDITING_LAYERS
from mzs_tools.core.db_manager import DatabaseError, DatabaseManager


def setup_test_environment(plugin_instance: Any, qgis_iface: Any, project_path: Path, monkeypatch: Any) -> tuple:
    """Set up test environment for project update tests.

    Args:
        plugin_instance: The plugin instance
        qgis_iface: QGIS interface mock
        project_path: Path to the project file
        monkeypatch: pytest monkeypatch fixture

    Returns:
        Tuple of (project, project_file)
    """
    project_file = project_path / "progetto_MS.qgz"
    project = QgsProject.instance()

    # Patch plugin methods and interface
    monkeypatch.setattr(plugin_instance, "show_project_update_dialog", lambda: None, raising=False)
    monkeypatch.setattr(qgis_iface, "addProject", Mock(), raising=False)

    # Disable rendering to prevent crashes during project read
    disable_rendering(project, qgis_iface)

    # Open the project
    project.read(str(project_file))

    return project, project_file


def disable_rendering(project: Any, qgis_iface: Any) -> None:
    """Disable map rendering to prevent crashes during tests.

    There is a known issue with QGIS when running tests - the map canvas tries to render even in headless mode,
    leading to labeling engine crashes. This function disables rendering on the map canvas.

    Args:
        project: QGIS project instance
        qgis_iface: QGIS interface mock
    """
    # Disable map canvas rendering if available
    if hasattr(qgis_iface, "mapCanvas") and qgis_iface.mapCanvas():
        canvas = qgis_iface.mapCanvas()
        canvas.setRenderFlag(False)
        canvas.freeze(True)


def patch_message_bar(monkeypatch: Any) -> None:
    """Patch MockMessageBar methods for testing.

    Args:
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(MockMessageBar, "clearWidgets", lambda x: None, raising=False)
    monkeypatch.setattr(MockMessageBar, "createMessage", lambda x, y, z: Mock(), raising=False)
    monkeypatch.setattr(MockMessageBar, "pushWidget", lambda x, y, z: Mock(), raising=False)
    monkeypatch.setattr(MockMessageBar, "popWidget", lambda x, y: Mock(), raising=False)


def perform_update(
    plugin_instance: Any,
    project: Any,
    project_file: Path,
    qgis_iface: Any,
    monkeypatch: Any,
    reload_project: bool = True,
) -> None:
    """Perform project update and reload.

    Args:
        plugin_instance: The plugin instance
        project: QGIS project instance
        project_file: Path to the project file
        qgis_iface: QGIS interface mock
        monkeypatch: pytest monkeypatch fixture
        reload_project: Whether to reload the project after update (default: True)
    """
    patch_message_bar(monkeypatch)
    # a reloaded project is checked through projectRead: update_current_project() checks only a project it did
    # not reload
    add_project = Mock(wraps=qgis_iface.addProject)
    monkeypatch.setattr(qgis_iface, "addProject", add_project, raising=False)
    check_project = Mock(wraps=plugin_instance.check_project)
    monkeypatch.setattr(plugin_instance, "check_project", check_project)
    plugin_instance.update_current_project()
    assert check_project.call_count == (0 if add_project.called else 1)

    if reload_project:
        # Manually load the updated project as addProject is mocked
        qgis_iface.addProject.assert_called_once_with(str(project_file))
        # Ensure rendering is disabled before reading the project
        disable_rendering(project, qgis_iface)
        project.read(str(project_file))

    plugin_instance.check_project()


def assert_no_layers_outside_layer_tree(project: QgsProject) -> None:
    """Every project layer must have a node in the layer tree.

    Layers removed only from the layer tree stay in the project until the event loop runs, are saved as
    hidden layers and are deleted during the next project read, crashing QGIS.
    """
    root = project.layerTreeRoot()
    hidden = [layer.name() for layer_id, layer in project.mapLayers().items() if root.findLayer(layer_id) is None]
    assert hidden == []


def verify_update_history(prj_manager: Any, project_version: str, check_history_table_before: bool = True) -> list:
    """Verify database update history and return applied SQL scripts.

    Args:
        prj_manager: Project manager instance
        project_version: Original project version before update
        check_history_table_before: Whether to check history table didn't exist before (default: True)

    Returns:
        List of applied SQL script names
    """
    # Enable row factory to access columns by name
    prj_manager.db.connection.row_factory = sqlite3.Row

    assert prj_manager.db.table_exists("mzs_tools_update_history") is True
    history = prj_manager.db.execute_query("SELECT * FROM mzs_tools_update_history")
    assert len(history) > 0

    sql_scripts_applied = []
    project_notes = []
    for record in history:
        assert record["from_version"] == project_version
        assert record["to_version"] == __version__
        if record["updated_component"] == "project":
            project_notes.append(record["notes"])
        else:
            sql_scripts_applied.append(record["notes"])

    # pre-2.0 projects are cleared and rebuilt first; every update ends with the completion record
    if check_history_table_before:
        assert "rebuilding project" in project_notes[0]
    assert "project updated successfully" in project_notes[-1]

    return sql_scripts_applied


def verify_sql_scripts_applied(sql_scripts_applied: list, project_version: str) -> None:
    """Verify that expected SQL migration scripts were applied.

    Args:
        sql_scripts_applied: List of applied SQL script names from history
        project_version: Original project version before update
    """
    expected_scripts = [script for version, script in DB_MIGRATION_SCRIPTS.items() if version > project_version]
    assert len(expected_scripts) == len(sql_scripts_applied)

    if len(expected_scripts) > 0:
        notes_str = " ".join(sql_scripts_applied)
        for script_file in expected_scripts:
            assert script_file in notes_str


@pytest.mark.parametrize(
    "project_fixture, version",
    [
        ("base_project_path_0_7", "0.7"),
        ("base_project_path_1_0", "1.0"),
        ("base_project_path_1_5", "1.5"),
        ("base_project_path_1_9_4", "1.9.4"),
    ],
)
def test_update_project_from_legacy(project_fixture, version, request, plugin, qgis_iface, prj_manager, monkeypatch):
    """Test updating a legacy (< 2.0.0) project to the current version."""
    base_project_path = request.getfixturevalue(project_fixture)
    plugin_instance = plugin(qgis_iface)

    # Setup test environment
    project, project_file = setup_test_environment(plugin_instance, qgis_iface, base_project_path, monkeypatch)

    # Check initial project state
    plugin_instance.check_project()
    project_version = prj_manager.project_version
    assert project_version == version
    assert prj_manager.is_mzs_project is True
    assert prj_manager.project_updateable is True
    # verify db < 2.0.0 has no history table
    assert prj_manager.db.table_exists("mzs_tools_update_history") is False

    # Perform update
    perform_update(plugin_instance, project, project_file, qgis_iface, monkeypatch)

    # Verify update results
    assert prj_manager.project_updateable is False
    assert prj_manager.project_version == __base_version__

    # Verify update history and SQL scripts
    sql_scripts_applied = verify_update_history(prj_manager, project_version, check_history_table_before=True)
    verify_sql_scripts_applied(sql_scripts_applied, project_version)


def test_update_project_from_1_9_4_with_data(
    plugin, qgis_iface, prj_manager, base_project_path_1_9_4_imported, monkeypatch
):
    """Test updating a project from version 1.9.4 to the current version with data."""
    plugin_instance = plugin(qgis_iface)

    # Setup test environment
    project, project_file = setup_test_environment(
        plugin_instance, qgis_iface, base_project_path_1_9_4_imported, monkeypatch
    )

    # Check initial project state
    plugin_instance.check_project()
    project_version = prj_manager.project_version
    assert project_version == "1.9.4"
    assert prj_manager.is_mzs_project is True
    assert prj_manager.project_updateable is True
    # verify db < 2.0.0 has no history table
    assert prj_manager.db.table_exists("mzs_tools_update_history") is False

    # Perform update
    perform_update(plugin_instance, project, project_file, qgis_iface, monkeypatch)

    # Verify update results
    assert prj_manager.project_updateable is False
    assert prj_manager.project_version == __base_version__

    # Verify update history and SQL scripts
    sql_scripts_applied = verify_update_history(prj_manager, project_version, check_history_table_before=True)
    verify_sql_scripts_applied(sql_scripts_applied, project_version)

    assert prj_manager.db_manager.get_row_count("sito_puntuale") == 8


def test_update_project_from_2_0_0(plugin, qgis_iface, prj_manager, base_project_path_2_0_0, monkeypatch):
    """Test updating a project from version 2.0.5 to the current version."""
    plugin_instance = plugin(qgis_iface)

    # Setup test environment (no addProject mock needed for 2.0+ projects)
    project_file = base_project_path_2_0_0 / "progetto_MS.qgz"
    project = QgsProject.instance()
    monkeypatch.setattr(plugin_instance, "show_project_update_dialog", lambda: None, raising=False)

    # Disable rendering to prevent crashes
    disable_rendering(project, qgis_iface)
    project.read(str(project_file))

    # Check initial project state
    plugin_instance.check_project()
    project_version = prj_manager.project_version
    assert project_version == "2.0.0"
    assert prj_manager.is_mzs_project is True
    assert prj_manager.project_updateable is True

    # Perform update (no project reload needed for 2.0+ projects)
    perform_update(plugin_instance, project, project_file, qgis_iface, monkeypatch, reload_project=False)

    # Verify update results
    assert prj_manager.project_updateable is False
    assert prj_manager.project_version == __base_version__

    # Verify update history and SQL scripts
    sql_scripts_applied = verify_update_history(prj_manager, project_version, check_history_table_before=False)
    verify_sql_scripts_applied(sql_scripts_applied, project_version)
    assert_no_layers_outside_layer_tree(project)


def test_update_project_from_2_0_5(plugin, qgis_iface, prj_manager, base_project_path_2_0_5, monkeypatch):
    """Test updating a project from version 2.0.5 to the current version."""
    plugin_instance = plugin(qgis_iface)

    # Setup test environment (no addProject mock needed for 2.0+ projects)
    project_file = base_project_path_2_0_5 / "progetto_MS.qgz"
    project = QgsProject.instance()
    monkeypatch.setattr(plugin_instance, "show_project_update_dialog", lambda: None, raising=False)

    # Disable rendering to prevent crashes
    disable_rendering(project, qgis_iface)
    project.read(str(project_file))

    # Check initial project state
    plugin_instance.check_project()
    project_version = prj_manager.project_version
    assert project_version == "2.0.5"
    assert prj_manager.is_mzs_project is True
    assert prj_manager.project_updateable is True
    sito_puntuale_id = prj_manager.find_layer_by_table_name_role("sito_puntuale", "editing")
    assert project.mapLayer(sito_puntuale_id).providerType() == "spatialite"

    # Perform update (no project reload needed for 2.0+ projects)
    perform_update(plugin_instance, project, project_file, qgis_iface, monkeypatch, reload_project=False)

    # Verify update results
    assert prj_manager.project_updateable is False
    assert prj_manager.project_version == __base_version__

    # the editing layers are replaced by OGR layers (2.0.9 migration step), with valid relations
    for table_name, layer_data in DEFAULT_EDITING_LAYERS.items():
        if layer_data["type"] == "group":
            continue
        layer_id = prj_manager.find_layer_by_table_name_role(table_name, "editing")
        assert layer_id is not None, f"a single editing layer of {table_name} is expected"
        assert project.mapLayer(layer_id).providerType() == "ogr", table_name
    assert prj_manager._check_default_project_relations()

    # Verify update history and SQL scripts
    sql_scripts_applied = verify_update_history(prj_manager, project_version, check_history_table_before=False)
    verify_sql_scripts_applied(sql_scripts_applied, project_version)


def test_failed_db_update_leaves_project_unchanged_and_update_can_be_repeated(
    plugin, qgis_iface, prj_manager, base_project_path_2_0_5, monkeypatch
):
    """A migration script failing after other scripts were applied restores the db; the update can be repeated."""
    plugin_instance = plugin(qgis_iface)
    project_file = base_project_path_2_0_5 / "progetto_MS.qgz"
    version_file = base_project_path_2_0_5 / "progetto" / "versione.txt"
    project = QgsProject.instance()
    monkeypatch.setattr(plugin_instance, "show_project_update_dialog", lambda: None, raising=False)
    disable_rendering(project, qgis_iface)
    project.read(str(project_file))
    plugin_instance.check_project()
    assert prj_manager.project_version == "2.0.5"

    def snapshot():
        return prj_manager.db.execute_query("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")

    schema_before = snapshot()
    version_file_before = version_file.read_text()

    # the last script fails after the previous ones have been executed
    original_execute_script_file = DatabaseManager.execute_script_file

    def failing_execute_script_file(self, script_path):
        original_execute_script_file(self, script_path)
        if script_path.name == DB_MIGRATION_SCRIPTS["2.0.8"]:
            raise DatabaseError("simulated failure")

    monkeypatch.setattr(DatabaseManager, "execute_script_file", failing_execute_script_file)
    critical = Mock()
    monkeypatch.setattr(QMessageBox, "critical", critical)
    patch_message_bar(monkeypatch)

    plugin_instance.update_current_project()

    critical.assert_called_once()
    assert snapshot() == schema_before
    assert version_file.read_text() == version_file_before
    assert prj_manager.project_version == "2.0.5"
    assert prj_manager.project_updateable is True

    # repeating the update (without the failure) succeeds
    monkeypatch.setattr(DatabaseManager, "execute_script_file", original_execute_script_file)
    perform_update(plugin_instance, project, project_file, qgis_iface, monkeypatch, reload_project=False)

    assert prj_manager.project_updateable is False
    assert prj_manager.project_version == __base_version__
    assert version_file.read_text() == __base_version__
    sql_scripts_applied = verify_update_history(prj_manager, "2.0.5", check_history_table_before=False)
    verify_sql_scripts_applied(sql_scripts_applied, "2.0.5")


def test_update_project_removes_hidden_db_layers(
    plugin, qgis_iface, prj_manager, base_project_path_2_0_5, monkeypatch
):
    """Hidden layers saved by layout group updates of versions < 2.0.9 are removed; other hidden layers are kept."""
    plugin_instance = plugin(qgis_iface)
    project_file = base_project_path_2_0_5 / "progetto_MS.qgz"
    db_file = base_project_path_2_0_5 / "db" / "indagini.sqlite"
    project = QgsProject.instance()
    monkeypatch.setattr(plugin_instance, "show_project_update_dialog", lambda: None, raising=False)
    disable_rendering(project, qgis_iface)
    project.read(str(project_file))
    plugin_instance.check_project()

    # the same providers used by the layout group layers
    hidden_db_layers = [
        QgsVectorLayer(f"dbname='{db_file}' table=\"stab_l1\" (geom)", "Zone stabili", "spatialite"),
        QgsVectorLayer(f"{db_file}|layername=stab_l23", "Zone stabili", "ogr"),
    ]
    other_hidden_layer = QgsVectorLayer("Point?crs=EPSG:32633", "other hidden layer", "memory")
    for layer in [*hidden_db_layers, other_hidden_layer]:
        assert layer.isValid()
        project.addMapLayer(layer, False)
    hidden_db_layer_ids = [layer.id() for layer in hidden_db_layers]
    other_hidden_layer_id = other_hidden_layer.id()

    perform_update(plugin_instance, project, project_file, qgis_iface, monkeypatch, reload_project=False)

    assert prj_manager.project_version == __base_version__
    assert all(project.mapLayer(layer_id) is None for layer_id in hidden_db_layer_ids)
    assert project.mapLayer(other_hidden_layer_id) is not None
    project.removeMapLayer(other_hidden_layer_id)
    assert_no_layers_outside_layer_tree(project)
