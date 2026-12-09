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

import importlib
from unittest.mock import Mock

from qgis.core import QgsProject, QgsSettings, QgsVectorLayer
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtWidgets import QDialog, QToolBar


def test_plugin_init(qgis_iface, monkeypatch):
    """Test that the QGIS plugin initializes without errors."""

    # mock qgis_iface.projectRead signal
    # qgis_iface.projectRead = Mock()
    # using Mock directly would influence other tests using the qgis_iface fixture
    # monkeypatch is cleaner as it only affects this test
    monkeypatch.setattr(qgis_iface, "projectRead", Mock(), raising=False)

    mod = importlib.import_module("mzs_tools.mzs_tools")
    main_class = mod.MzSTools
    main_class = main_class(qgis_iface)  # execute __init__
    try:
        assert main_class is not None
        assert hasattr(main_class, "initGui")
        assert hasattr(main_class, "unload")
        assert hasattr(main_class, "log")
        assert hasattr(main_class, "prj_manager")
    finally:
        # the translator is installed application-wide: remove it, or later tests would depend on when the garbage
        # collector deletes this plugin instance (referenced by the projectRead mock)
        if main_class.translator is not None:
            QCoreApplication.removeTranslator(main_class.translator)


def test_plugin_init_with_fixture(plugin, qgis_iface):
    """Test that the QGIS plugin initializes without errors using the plugin fixture."""
    plugin_instance = plugin(qgis_iface)  # execute __init__

    assert plugin_instance is not None
    assert hasattr(plugin_instance, "initGui")
    assert hasattr(plugin_instance, "unload")
    assert hasattr(plugin_instance, "log")
    assert hasattr(plugin_instance, "prj_manager")

    # the GUI is created by initGui(): QGIS does not call unload() if the plugin fails to load
    toolbars = qgis_iface.mainWindow().findChildren(QToolBar)
    assert "MzSTools" not in [toolbar.objectName() for toolbar in toolbars]


def test_plugin_init_with_locale_it(plugin, qgis_iface, monkeypatch):
    """Test that the QGIS plugin initializes with Italian locale without errors."""

    monkeypatch.setattr(
        QgsSettings,
        "value",
        lambda self, key, defaultValue=None, type=None: "it" if key == "locale/userLocale" else defaultValue,
    )

    plugin_instance = plugin(qgis_iface)
    # the translator is removed by the plugin fixture at teardown
    assert plugin_instance is not None
    assert plugin_instance.translator is not None
    # quick test of translations
    assert plugin_instance.tr("MzSTools") == "MzSTools"  # plugin name should not be translated
    assert plugin_instance.tr("New project") == "Nuovo progetto"


def test_plugin_initGui_and_unload(plugin, qgis_iface, monkeypatch, qtbot):
    """Test that the plugin's initGui and unload methods can be called without errors."""
    # no locale translator: the action texts are the untranslated source strings, whatever the user locale
    monkeypatch.setattr("mzs_tools.mzs_tools.install_translator", lambda: None)
    plugin_instance = plugin(qgis_iface)

    # monkeypatch qgis_iface missing methods used in initGui
    monkeypatch.setattr(qgis_iface, "addPluginToDatabaseMenu", Mock(), raising=False)
    monkeypatch.setattr(qgis_iface, "removePluginDatabaseMenu", Mock(), raising=False)
    monkeypatch.setattr(qgis_iface, "pluginHelpMenu", Mock(), raising=False)
    monkeypatch.setattr(qgis_iface, "registerOptionsWidgetFactory", Mock(), raising=False)
    monkeypatch.setattr(qgis_iface, "unregisterOptionsWidgetFactory", Mock(), raising=False)

    # Call initGui
    plugin_instance.initGui()

    assert len(plugin_instance.actions) > 0
    action_texts = [action.text() for action in plugin_instance.actions]
    assert "New project" in action_texts

    toolbar = plugin_instance.toolbar
    main_window = qgis_iface.mainWindow()
    assert toolbar in main_window.findChildren(QToolBar)

    # Call unload: the toolbar is owned by the main window, it must be removed and deleted, not only dereferenced
    with qtbot.waitSignal(toolbar.destroyed, timeout=5000):
        plugin_instance.unload()

    # plugin_instance should not have toolbar anymore
    assert not hasattr(plugin_instance, "toolbar")
    assert sip.isdeleted(toolbar)


def test_unload_cancels_running_tasks(plugin_with_gui):
    """Background tasks still running when the plugin is unloaded are cancelled, ended ones are left alone."""
    running_merge = Mock(is_running=True)
    running_import = Mock(is_running=True)
    ended_export = Mock(is_running=False)
    plugin_with_gui.merge_task_manager = running_merge
    plugin_with_gui.dlg_import_data = Mock(import_data_task_manager=running_import)
    plugin_with_gui.dlg_export_data = Mock(export_data_task_manager=ended_export)

    plugin_with_gui.unload()

    running_merge.cancel_tasks.assert_called_once()
    running_import.cancel_tasks.assert_called_once()
    ended_export.cancel_tasks.assert_not_called()


def test_unload_deletes_dialogs(plugin_with_gui, qgis_iface, qtbot):
    """The dialogs are children of the QGIS main window: unload deletes them, a reload must not leave them behind."""
    dialog = QDialog(qgis_iface.mainWindow())
    plugin_with_gui.dlg_plugin_info = dialog

    with qtbot.waitSignal(dialog.destroyed, timeout=5000):
        plugin_with_gui.unload()

    assert plugin_with_gui.dlg_plugin_info is None


def test_new_project_refused_with_unsaved_layers(plugin, qgis_iface, qgis_new_project, monkeypatch):
    """New projects are built in the current QGIS project: an unsaved project with layers must be closed first."""
    plugin_instance = plugin(qgis_iface)
    warning = Mock()
    monkeypatch.setattr("mzs_tools.mzs_tools.QMessageBox.warning", warning)
    create_dialog = Mock()
    monkeypatch.setattr("mzs_tools.mzs_tools.DlgCreateProject", create_dialog)
    merge_dialog = Mock()
    monkeypatch.setattr("mzs_tools.mzs_tools.DlgMergeProjects", merge_dialog)

    project = QgsProject.instance()
    project.addMapLayer(QgsVectorLayer("Point?crs=EPSG:32633", "unsaved", "memory"))
    try:
        plugin_instance.on_new_project_action()
        plugin_instance.on_merge_projects_action()
    finally:
        project.clear()

    assert warning.call_count == 2
    create_dialog.assert_not_called()
    merge_dialog.assert_not_called()


# def test_check_project_read_signal(plugin, qgis_iface, monkeypatch):
#     """Test that the plugin connects to the projectRead signal without errors."""
#     # monkeypatch qgis_iface.projectRead to be a Mock
#     # monkeypatch.setattr(qgis_iface, "projectRead", Mock(), raising=False)

#     plugin_instance = plugin(qgis_iface)

#     # Ensure that the projectRead signal's connect method was called
#     plugin_instance.check_project()
