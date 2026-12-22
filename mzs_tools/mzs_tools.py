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
from functools import partial
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsProject,
)
from qgis.gui import QgisInterface
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QAction,
    QFileDialog,
    QMenu,
    QMessageBox,
    QToolButton,
)

from .__about__ import DIR_PLUGIN_ROOT, __title__, __version__
from .core.constants import get_applicable_migration_steps, is_version_older
from .core.mzs_project_manager import MzSProjectManager
from .gui.dlg_clean_polygons import DlgCleanPolygons
from .gui.dlg_create_project import DlgCreateProject
from .gui.dlg_export_data import DlgExportData
from .gui.dlg_fix_layers import DlgFixLayers
from .gui.dlg_import_data import DlgImportData
from .gui.dlg_info import DlgPluginInfo
from .gui.dlg_load_ogc_services import DlgLoadOgcServices
from .gui.dlg_manage_attachments import DlgManageAttachments
from .gui.dlg_merge_projects import DlgMergeProjects
from .gui.dlg_metadata_edit import DlgMetadataEdit
from .gui.dlg_ms3_planning import DlgMS3Planning
from .gui.dlg_settings import PlgOptionsFactory
from .gui.dlg_survey_report import DlgSurveyReport
from .gui.dock_project_dashboard import DockProjectDashboard
from .gui.dock_survey_dashboard import DockSurveyDashboard
from .plugin_utils.db_utils import check_mdb_connection
from .plugin_utils.dependency_manager import DependencyManager
from .plugin_utils.logging import MzSToolsLogger
from .plugin_utils.misc import install_translator, remove_message_bar_item, require_mzs_project
from .processing.provider import MzSToolsProvider
from .tasks.merge_projects_task_manager import MergeProjectsTaskManager


class MzSTools:
    def __init__(self, iface):
        self.iface: QgisInterface = iface
        self.log = MzSToolsLogger.log

        self.translator = install_translator()

        # Plugin dialogs
        self.dlg_create_project = None
        self.dlg_metadata_edit = None
        self.dlg_plugin_info = None
        self.dock_survey_dashboard = None
        self.survey_dashboard_action = None
        self.dock_project_dashboard = None
        self.project_dashboard_action = None
        self.dlg_import_data = None
        self.dlg_export_data = None
        self.dlg_fix_layers = None
        self.dlg_clean_polygons = None
        self.dlg_survey_report = None
        self.dlg_ms3_planning = None
        self.dlg_load_ogc_services = None
        self.dlg_merge_projects = None
        self.dlg_manage_attachments = None
        self.merge_task_manager = None
        # message bar item with the "Update project" button, shown when the user postpones the update
        self.update_message = None
        self.issues_message = None
        self.provider = None

        self.actions = []
        self.always_enabled_actions = []  # Actions that remain enabled regardless of project state
        # Keep reference to help_action as it's needed in unload()
        self.help_action = None
        self.menu = self.tr("&MzS Tools")

        # delayed calls, stopped on unload so that they never fire into an unloaded plugin.
        # Connected to bound methods: a lambda capturing self would create a reference cycle keeping the plugin
        # instance (and its installed translator) alive after it is dropped
        self.update_dialog_timer = QTimer()
        self.update_dialog_timer.setSingleShot(True)
        self.update_dialog_timer.setInterval(2000)
        self.update_dialog_timer.timeout.connect(self._on_update_dialog_timeout)
        # the project issues are reported once the project has been loaded
        self.issues_report_timer = QTimer()
        self.issues_report_timer.setSingleShot(True)
        self.issues_report_timer.setInterval(0)
        self.issues_report_timer.timeout.connect(self._on_issues_report_timeout)

        # create the project manager instance (initialized by check_project() in initGui)
        self.prj_manager = MzSProjectManager.instance()

        # initialize dependency manager
        self.dependency_manager = DependencyManager()

    def add_action(
        self,
        icon_path,
        text,
        callback,
        enabled_flag=True,
        add_to_menu=True,
        add_to_toolbar=True,
        status_tip=None,
        whats_this=None,
        parent=None,
        always_enabled=False,
    ):
        icon = QIcon(icon_path)
        action = QAction(icon, text, parent)  # type: ignore[arg-type]
        # callbacks take no arguments: discard the "checked" argument of triggered(bool)
        action.triggered.connect(lambda _checked=False: callback())
        action.setEnabled(enabled_flag)

        if status_tip is not None:
            action.setStatusTip(status_tip)
        if whats_this is not None:
            action.setWhatsThis(whats_this)
        if add_to_toolbar:
            self.toolbar.addAction(action)
        if add_to_menu:
            self.iface.addPluginToDatabaseMenu(self.menu, action)  # type: ignore[arg-type]

        self.actions.append(action)
        if always_enabled:
            self.always_enabled_actions.append(action)

        return action

    def initProcessing(self):
        self.provider = MzSToolsProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        self.toolbar = self.iface.addToolBar("MzS Tools")
        self.toolbar.setObjectName("MzSTools")

        self.initProcessing()

        # settings page within the QGIS preferences menu
        self.options_factory = PlgOptionsFactory()
        self.iface.registerOptionsWidgetFactory(self.options_factory)

        ico_nuovo_progetto = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_nuovo_progetto.png"
        ico_info = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_info.png"
        ico_importa = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_importa.png"
        ico_esporta = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_esporta.png"

        project_menu_button = QToolButton(self.toolbar)
        project_menu_button.setIcon(QIcon(str(ico_nuovo_progetto)))
        project_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        project_menu_button.setToolTip(self.tr("Tools for managing MzS Tools project and database"))
        menu_project = QMenu(project_menu_button)
        self.toolbar.addWidget(project_menu_button)

        new_project_action = self.add_action(
            str(ico_nuovo_progetto),
            text=self.tr("New project"),
            status_tip=self.tr("Create a new MzS Tools project for the provided municipality"),
            callback=self.on_new_project_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
            always_enabled=True,
        )
        menu_project.addAction(new_project_action)  # type: ignore[arg-type]

        open_standard_project_action = self.add_action(
            QgsApplication.getThemeIcon("mIconDataDefine.svg"),
            text=self.tr("Open a 'Standard MS' project"),
            status_tip=self.tr(
                "Open an existing 'Standard MS' project and import the data in a new MzS Tools project"
            ),
            callback=partial(self.on_new_project_action, import_data=True),
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
            always_enabled=True,
        )
        menu_project.addAction(open_standard_project_action)  # type: ignore[arg-type]

        merge_projects_action = self.add_action(
            QgsApplication.getThemeIcon("mActionMergeFeatures.svg"),
            text=self.tr("Merge MzS Tools projects"),
            status_tip=self.tr("Create a new multi-municipality MzS Tools project by merging existing projects"),
            callback=self.on_merge_projects_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
            always_enabled=True,
        )
        menu_project.addAction(merge_projects_action)  # type: ignore[arg-type]

        menu_project.addSeparator()

        backup_db_action = self.add_action(
            QgsApplication.getThemeIcon("mActionNewFileGeodatabase.svg"),
            text=self.tr("Backup database"),
            status_tip=self.tr("Backup the current MzS Tools project database"),
            callback=self.on_backup_db_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_project.addAction(backup_db_action)  # type: ignore[arg-type]

        backup_project_action = self.add_action(
            QgsApplication.getThemeIcon("mIconAuxiliaryStorage.svg"),
            text=self.tr("Backup project"),
            status_tip=self.tr("Backup the entire MzS Tools project"),
            callback=self.on_backup_project_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_project.addAction(backup_project_action)  # type: ignore[arg-type]

        check_attachments_action = self.add_action(
            QgsApplication.getThemeIcon("mActionFolder.svg"),
            text=self.tr("Check file attachments"),
            status_tip=self.tr("Check, collect and consolidate file attachments"),
            callback=self.on_check_attachments_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_project.addAction(check_attachments_action)  # type: ignore[arg-type]

        menu_project.addSeparator()

        edit_metadata_action = self.add_action(
            QgsApplication.getThemeIcon("mActionEditHtml.svg"),
            text=self.tr("Edit project metadata"),
            callback=self.on_edit_metadata_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_project.addAction(edit_metadata_action)  # type: ignore[arg-type]

        project_menu_button.setMenu(menu_project)

        layers_menu_button = QToolButton(self.toolbar)
        layers_menu_button.setIcon(QgsApplication.getThemeIcon("mIconLayerTree.svg"))
        layers_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        layers_menu_button.setToolTip(self.tr("Tools for managing MzS Tools QGIS layers"))
        menu_layers = QMenu(layers_menu_button)
        self.toolbar.addWidget(layers_menu_button)
        add_default_layers_action = self.add_action(
            QgsApplication.getThemeIcon("mActionAddLayer.svg"),
            text=self.tr("Replace/repair default MzS Tools project layers"),
            status_tip=self.tr("Replace or repair the default MzS Tools project layers to fix common issues"),
            callback=self.on_add_default_layers_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_layers.addAction(add_default_layers_action)  # type: ignore[arg-type]

        load_default_print_layouts_action = self.add_action(
            QgsApplication.getThemeIcon("mIconLayout.svg"),
            text=self.tr("Load default MzS Tools print layouts"),
            status_tip=self.tr("Load the default MzS Tools print layouts, existing layouts will be preserved"),
            callback=self.on_load_default_print_layouts_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_layers.addAction(load_default_print_layouts_action)  # type: ignore[arg-type]

        clean_polygons_action = self.add_action(
            QgsApplication.getThemeIcon("mIconTopologicalEditing.svg"),
            text=self.tr("Clean polygon topology"),
            status_tip=self.tr("Remove overlaps, small polygons and small gaps in the Stab, Instab and Geotec layers"),
            callback=self.on_clean_polygons_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_layers.addAction(clean_polygons_action)  # type: ignore[arg-type]

        menu_layers.addSeparator()

        load_ogc_services_action = self.add_action(
            QgsApplication.getThemeIcon("mActionAddWmsLayer.svg"),
            text=self.tr("Load WMS/WFS services"),
            status_tip=self.tr(
                "Load useful OGC services (such as regional CTR and MS services) in the current project"
            ),
            callback=self.on_load_ogc_services_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_layers.addAction(load_ogc_services_action)  # type: ignore[arg-type]
        layers_menu_button.setMenu(menu_layers)

        data_menu_button = QToolButton(self.toolbar)
        data_menu_button.setIcon(QgsApplication.getThemeIcon("mIconTableLayer.svg"))
        data_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        data_menu_button.setToolTip(self.tr("Data management"))
        menu_data = QMenu(data_menu_button)
        self.toolbar.addWidget(data_menu_button)

        import_data_action = self.add_action(
            str(ico_importa),
            text=self.tr("Import project folder from geodatabase"),
            callback=self.on_import_data_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_data.addAction(import_data_action)  # type: ignore[arg-type]

        export_data_action = self.add_action(
            str(ico_esporta),
            text=self.tr("Export data to Ms standard data structure"),
            callback=self.on_export_data_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_data.addAction(export_data_action)  # type: ignore[arg-type]

        menu_data.addSeparator()

        self.survey_dashboard_action = self.add_action(
            QgsApplication.getThemeIcon("mActionFormView.svg"),
            text=self.tr("Survey data dashboard"),
            status_tip=self.tr("Browse and edit sites, surveys and parameters, with survey log graphs"),
            callback=self.on_survey_dashboard_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        self.survey_dashboard_action.setCheckable(True)
        menu_data.addAction(self.survey_dashboard_action)  # type: ignore[arg-type]

        ico_survey_report = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_survey_report.svg"
        survey_report_action = self.add_action(
            str(ico_survey_report),
            text=self.tr("Survey report"),
            status_tip=self.tr(
                "HTML report of the surveys of a type, SMS stratigraphic columns per Tipo_z, Vs profiles and NTC 2018 subsoil category"
            ),
            callback=self.on_survey_report_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_data.addAction(survey_report_action)  # type: ignore[arg-type]

        ico_ms3_planning = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_ms3_planning.svg"
        ms3_planning_action = self.add_action(
            str(ico_ms3_planning),
            text=self.tr("MS3 survey planning"),
            status_tip=self.tr(
                "Control point analysis of the existing surveys and planning of the MS3 survey campaign (Porchia et al., 2026)"
            ),
            callback=self.on_ms3_planning_action,
            parent=self.iface.mainWindow(),
            add_to_toolbar=False,
        )
        menu_data.addAction(ms3_planning_action)  # type: ignore[arg-type]
        data_menu_button.setMenu(menu_data)

        self.toolbar.addSeparator()

        ico_dashboard = DIR_PLUGIN_ROOT / "resources" / "icons" / "ico_dashboard.svg"
        self.project_dashboard_action = self.add_action(
            str(ico_dashboard),
            text=self.tr("Project dashboard"),
            status_tip=self.tr(
                "Project statistics, charts, deliverables status and Standard MS 4.2 compliance checks"
            ),
            callback=self.on_project_dashboard_action,
            parent=self.iface.mainWindow(),
        )
        self.project_dashboard_action.setCheckable(True)

        self.toolbar.addSeparator()

        # -- Tools menu button
        tools_menu_button = QToolButton(self.toolbar)  # Set toolbar as parent
        tools_menu_button.setIcon(QgsApplication.getThemeIcon("mActionOptions.svg"))
        tools_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        tools_menu_button.setToolTip(self.tr("Additional Tools and Plugin Info"))
        tools_menu = QMenu(tools_menu_button)  # Set button as parent for menu
        self.toolbar.addWidget(tools_menu_button)

        settings_action = self.add_action(
            QgsApplication.getThemeIcon("mActionOptions.svg"),
            text=self.tr("MzS Tools Settings"),
            callback=lambda: self.iface.showOptionsDialog(currentPage=f"mOptionsPage{__title__}"),
            # parent=self.iface.mainWindow(),
            add_to_toolbar=False,
            always_enabled=True,
        )
        tools_menu.addAction(settings_action)  # type: ignore[arg-type]

        dependency_manager_action = self.add_action(
            QgsApplication.getThemeIcon("mIconPythonFile.svg"),
            text=self.tr("Check Plugin Dependencies"),
            status_tip=self.tr("Check Python dependencies and Java JVM for Access database support"),
            callback=self.on_dependency_manager_action,
            # parent=self.iface.mainWindow(),
            add_to_toolbar=False,
            always_enabled=True,
        )
        tools_menu.addAction(dependency_manager_action)  # type: ignore[arg-type]

        self.help_action = self.add_action(
            str(ico_info),
            text=self.tr("MzS Tools Help"),
            callback=self.on_help_action,
            # parent=self.iface.mainWindow(),
            add_to_toolbar=False,
            always_enabled=True,
        )
        tools_menu.addAction(self.help_action)  # type: ignore[arg-type]

        tools_menu_button.setMenu(tools_menu)

        # add the help action to the QGIS plugin help menu
        self.iface.pluginHelpMenu().addAction(self.help_action)  # type: ignore[arg-type]

        # connected last: QGIS does not call unload() if initGui() fails, and no slot of a plugin that failed to
        # load must stay connected
        self.iface.projectRead.connect(self.check_project)
        # check project also when clicking on "New project" in the QGIS interface, to reinit the project manager
        # https://qgis.org/pyqgis/master/gui/QgisInterface.html#qgis.gui.QgisInterface.newProjectCreated
        self.iface.newProjectCreated.connect(self.check_project)
        # closing a project emits neither projectRead nor newProjectCreated
        QgsProject.instance().cleared.connect(self._on_project_cleared)

        # set up the project manager and the actions for the project already open (plugin enabled or reloaded)
        self.check_project()

    def unload(self):
        self.update_dialog_timer.stop()
        self.issues_report_timer.stop()

        # cancel the background tasks still running: they must not outlive the plugin
        task_managers = (
            self.merge_task_manager,
            self.dlg_import_data.import_data_task_manager if self.dlg_import_data is not None else None,
            self.dlg_export_data.export_data_task_manager if self.dlg_export_data is not None else None,
            self.dlg_manage_attachments.manager if self.dlg_manage_attachments is not None else None,
        )
        for task_manager in task_managers:
            if task_manager is not None and task_manager.is_running:
                task_manager.cancel_tasks()

        # the dialogs are children of the QGIS main window: delete them, or every plugin reload leaves a set behind
        # (closing the clean polygons dialog cancels a running cleanup task)
        for dialog_attr in (
            "dlg_create_project",
            "dlg_metadata_edit",
            "dlg_plugin_info",
            "dlg_import_data",
            "dlg_export_data",
            "dlg_fix_layers",
            "dlg_clean_polygons",
            "dlg_survey_report",
            "dlg_ms3_planning",
            "dlg_load_ogc_services",
            "dlg_merge_projects",
            "dlg_manage_attachments",
        ):
            dialog = getattr(self, dialog_attr)
            if dialog is not None:
                dialog.close()
                dialog.deleteLater()
                setattr(self, dialog_attr, None)

        self._remove_update_message()
        self._remove_issues_message()

        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

        # disconnect the project signals and close db connections
        if self.prj_manager:
            self.prj_manager.shutdown()

        # Clean up preferences panel in QGIS settings
        self.iface.unregisterOptionsWidgetFactory(self.options_factory)

        if self.dock_survey_dashboard is not None:
            self.dock_survey_dashboard.cleanup()
            self.iface.removeDockWidget(self.dock_survey_dashboard)
            self.dock_survey_dashboard.deleteLater()
            self.dock_survey_dashboard = None

        if self.dock_project_dashboard is not None:
            self.dock_project_dashboard.cleanup()
            self.iface.removeDockWidget(self.dock_project_dashboard)
            self.dock_project_dashboard.deleteLater()
            self.dock_project_dashboard = None

        for action in self.actions:
            self.iface.removePluginDatabaseMenu(self.menu, action)
            action.deleteLater()
        self.actions = []
        self.always_enabled_actions = []
        # the toolbar is owned by the QGIS main window: remove and delete it, with its actions and menu buttons
        self.iface.mainWindow().removeToolBar(self.toolbar)
        self.toolbar.deleteLater()
        del self.toolbar

        # remove the help action from the QGIS plugin help menu
        self.iface.pluginHelpMenu().removeAction(self.help_action)  # type: ignore[arg-type]
        del self.help_action

        # disconnect QgisInterface signals
        self.iface.projectRead.disconnect(self.check_project)
        self.iface.newProjectCreated.disconnect(self.check_project)
        QgsProject.instance().cleared.disconnect(self._on_project_cleared)

        if self.translator is not None:
            QCoreApplication.removeTranslator(self.translator)
            self.translator = None

    def enable_plugin_actions(self, enabled: bool = False):
        for action in self.actions:
            if action not in self.always_enabled_actions:
                action.setEnabled(enabled)

    # action callbacks --------------------------------------------------------

    def _ensure_no_open_project(self) -> bool:
        """Return True if no project is open, otherwise warn the user and return False.

        New projects are built in the current QGIS project: the layers of an open project, saved or not, would end
        up in them.
        """
        project = QgsProject.instance()
        if not project.fileName() and project.count() == 0:
            return True
        QMessageBox.warning(
            self.iface.mainWindow(),
            self.tr("MzS Tools"),
            self.tr("Close the current project before creating a new one."),
        )
        return False

    def on_new_project_action(self, import_data=False):
        if not self._ensure_no_open_project():
            return

        if import_data:
            if not self.dependency_manager.check_python_dependencies():
                reply = self._show_missing_dependencies_dialog()
                if not reply:
                    return

            QMessageBox.information(
                self.iface.mainWindow(),
                self.tr("MzS Tools"),
                self.tr(
                    "This tool allows to open an existing Seismic Microzonation project based on italian 'Standard MS' "
                    "by creating a new MzS Tools project for the provided municipality and then importing the data from the 'Standard MS' project.\n\n"
                    "The original project data format must be: \n\n"
                    "- Microsoft Access database, SQLite database or CSV files ('CdI_Tabelle')\n"
                    "- Shapefiles (vector layers such as 'Instab', 'Geotec', etc.)"
                ),
            )

        if self.dlg_create_project is None:
            self.dlg_create_project = DlgCreateProject(self.iface.mainWindow())

        result = self.dlg_create_project.exec()

        if result:
            dir_out = self.dlg_create_project.output_dir_widget.lineEdit().text()
            comune_name = self.dlg_create_project.comune_line_edit.text().split(" (")[0]
            cod_istat = self.dlg_create_project.cod_istat_line_edit.text()
            study_author = self.dlg_create_project.study_author_line_edit.text()
            author_email = self.dlg_create_project.author_email_line_edit.text()
            self.log(
                f"Creating new MzS Tools project in {dir_out} for {comune_name} ({cod_istat}). Author: {study_author} ({author_email})"
            )
            project_path = None
            try:
                project_path = self.prj_manager.create_project(
                    comune_name, cod_istat, study_author, author_email, dir_out
                )
            except Exception as e:
                err_msg = self.tr("Error during project creation")
                self.log(f"{err_msg}: {e} ", log_level=2)
                self.log(traceback.format_exc(), log_level=2)
                QMessageBox.critical(self.iface.mainWindow(), self.tr("MzS Tools error"), f'{err_msg}:\n"{str(e)}"')
                # create_project() already removed the incomplete project
                return

            if import_data:
                self.on_import_data_action()

            elif project_path:
                msg = self.tr("Project created successfully in:")
                self.log(f"{msg} {project_path}", push=True, duration=0)

    def on_merge_projects_action(self):
        if not self._ensure_no_open_project():
            return

        if self.dlg_merge_projects is None:
            self.dlg_merge_projects = DlgMergeProjects(self.iface.mainWindow())

        if not self.dlg_merge_projects.exec():
            return

        sources = self.dlg_merge_projects.selected_projects()
        dir_out = self.dlg_merge_projects.output_dir()
        project_name = self.dlg_merge_projects.project_name()
        self.log(
            f"Creating merged MzS Tools project '{project_name}' in {dir_out} from: {[str(s.path) for s in sources]}"
        )
        try:
            self.prj_manager.create_merged_project(project_name, [s.cod_istat for s in sources], dir_out)
        except Exception as e:
            err_msg = self.tr("Error during project creation")
            self.log(f"{err_msg}: {e} ", log_level=2)
            self.log(traceback.format_exc(), log_level=2)
            QMessageBox.critical(self.iface.mainWindow(), self.tr("MzS Tools error"), f'{err_msg}:\n"{str(e)}"')
            # create_merged_project() already removed the incomplete project
            return

        self.merge_task_manager = MergeProjectsTaskManager(sources)
        self.merge_task_manager.start_merge_tasks()

    def on_load_ogc_services_action(self):
        if self.dlg_load_ogc_services is None:
            self.dlg_load_ogc_services = DlgLoadOgcServices(self.iface.mainWindow())
        self.dlg_load_ogc_services.exec()

    @require_mzs_project
    def on_add_default_layers_action(self):
        if self.dlg_fix_layers is None:
            self.dlg_fix_layers = DlgFixLayers(self.iface.mainWindow())
        self.dlg_fix_layers.exec()

    @require_mzs_project
    def on_clean_polygons_action(self):
        if self.dlg_clean_polygons is None:
            self.dlg_clean_polygons = DlgCleanPolygons(self.iface.mainWindow())
        self.dlg_clean_polygons.show()
        self.dlg_clean_polygons.raise_()
        self.dlg_clean_polygons.activateWindow()

    @require_mzs_project
    def on_survey_report_action(self):
        if self.dlg_survey_report is None:
            self.dlg_survey_report = DlgSurveyReport(self.iface.mainWindow())
        self.dlg_survey_report.refresh()
        self.dlg_survey_report.show()
        self.dlg_survey_report.raise_()
        self.dlg_survey_report.activateWindow()

    @require_mzs_project
    def on_ms3_planning_action(self):
        if self.dlg_ms3_planning is None:
            self.dlg_ms3_planning = DlgMS3Planning(self.iface.mainWindow())
        self.dlg_ms3_planning.refresh()
        self.dlg_ms3_planning.show()
        self.dlg_ms3_planning.raise_()
        self.dlg_ms3_planning.activateWindow()

    @require_mzs_project
    def on_load_default_print_layouts_action(self):
        button = QMessageBox.question(
            self.iface.mainWindow(),
            self.tr("MzS Tools - Load default print layouts"),
            self.tr(
                "Load the default MzS Tools print layouts. The existing layouts will be preserved.\n\nDo you want to proceed?"
            ),
        )
        if button == QMessageBox.StandardButton.Yes:
            self.prj_manager.backup_print_layouts(backup_label="backup", backup_timestamp=True)
            self.prj_manager.load_print_layouts()
            self.log(self.tr("Print layouts loaded."), log_level=3, push=True, duration=0)

    @require_mzs_project
    def on_import_data_action(self):
        if self.prj_manager.is_multi_comune:
            self._show_not_available_for_multi_comune()
            return
        if self.dlg_import_data is None:
            self.dlg_import_data = DlgImportData(self.iface.mainWindow())

        indagini_count = self.prj_manager.count_indagini_data()
        # self.log(f"Indagini data count: {indagini_count}", log_level=4)
        prj_contains_indagini_data = False
        sequences_gt_0 = False
        for _tab, count in indagini_count.items():
            # count[0] is the table rows count, count[1] is the sequence for the primary key
            if count[0] > 0:
                prj_contains_indagini_data = True
            if count[1] > 0:
                sequences_gt_0 = True

        if prj_contains_indagini_data:
            title = self.tr("Warning!")
            message = self.tr(
                "The project already contains 'Indagini' data (siti, indagini, parametri, curve)."
                "\n\nThe imported data numeric IDs (and composite ID such as 'ID_SPU', 'ID_INDPU', etc.), will be different from the original data."
                "\n\nTo preserve the original IDs, use a new, empy project, or delete all punctual and linear sites before running the import tool."
            )
            QMessageBox.warning(self.iface.mainWindow(), title, message)
            self.dlg_import_data.reset_sequences = False
        else:
            self.dlg_import_data.reset_sequences = sequences_gt_0

        if not self.dependency_manager.check_python_dependencies():
            reply = self._show_missing_dependencies_dialog()
            if not reply:
                return

        self.dlg_import_data.exec()

    @require_mzs_project
    def on_export_data_action(self):
        if self.prj_manager.is_multi_comune:
            self._show_not_available_for_multi_comune()
            return
        if self.dlg_export_data is None:
            self.dlg_export_data = DlgExportData(self.iface.mainWindow())

        if not self.dependency_manager.check_python_dependencies():
            reply = self._show_missing_dependencies_dialog()
            if not reply:
                return

        self.dlg_export_data.exec()

    def on_survey_dashboard_action(self):
        if not self.survey_dashboard_action.isChecked():
            # hiding is allowed with or without a project
            if self.dock_survey_dashboard is not None:
                self.dock_survey_dashboard.setUserVisible(False)
            return
        if not self.prj_manager.is_mzs_project:
            # the action is checkable: undo the toggle refused by require_mzs_project
            self.survey_dashboard_action.setChecked(False)
        self._show_survey_dashboard()

    @require_mzs_project
    def _show_survey_dashboard(self):
        if self.dock_survey_dashboard is None:
            self.dock_survey_dashboard = DockSurveyDashboard(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_survey_dashboard)
            self.dock_survey_dashboard.visibilityChanged.connect(self.survey_dashboard_action.setChecked)
            self.dock_survey_dashboard.on_project_changed()
        self.dock_survey_dashboard.setUserVisible(True)

    def on_project_dashboard_action(self):
        if not self.project_dashboard_action.isChecked():
            # hiding is allowed with or without a project
            if self.dock_project_dashboard is not None:
                self.dock_project_dashboard.setUserVisible(False)
            return
        if not self.prj_manager.is_mzs_project:
            # the action is checkable: undo the toggle refused by require_mzs_project
            self.project_dashboard_action.setChecked(False)
        self._show_project_dashboard()

    @require_mzs_project
    def _show_project_dashboard(self):
        if self.dock_project_dashboard is None:
            self.dock_project_dashboard = DockProjectDashboard(self.iface, self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_project_dashboard)
            self.dock_project_dashboard.visibilityChanged.connect(self.project_dashboard_action.setChecked)
            self.dock_project_dashboard.on_project_changed()
        self.dock_project_dashboard.setUserVisible(True)

    def _show_not_available_for_multi_comune(self):
        QMessageBox.information(
            self.iface.mainWindow(),
            self.tr("MzS Tools"),
            self.tr("This tool is not available for multi-municipality projects."),
        )

    @require_mzs_project
    def on_backup_db_action(self):
        try:
            backup_path = self.prj_manager.backup_database()
        except Exception as e:
            err_msg = self.tr("Error during database backup:")
            self.log(f"{err_msg} {e}", log_level=2)
            self.log(traceback.format_exc(), log_level=2)
            QMessageBox.critical(self.iface.mainWindow(), self.tr("MzS Tools error"), f"{err_msg}\n{str(e)}")
            return

        if backup_path:
            msg = self.tr("Database backup created in:")
            self.log(f"{msg} {backup_path}", log_level=3, push=True, duration=10)

    @require_mzs_project
    def on_backup_project_action(self):
        backup_dir = QFileDialog.getExistingDirectory(
            self.iface.mainWindow(),
            self.tr("Select backup directory"),
            str(self.prj_manager.project_path.parent),
            QFileDialog.Option.ShowDirsOnly,
        )
        if not backup_dir:
            return

        msg = None
        if backup_dir == str(self.prj_manager.project_path):
            msg = self.tr(
                "The backup directory cannot be the same as the project directory. Select a different directory."
            )
            QMessageBox.warning(self.iface.mainWindow(), self.tr("Warning"), msg)
            return
        if (Path(backup_dir) / "db" / "indagini.sqlite").exists():
            msg = self.tr(
                "The selected directory seems to contain an MzS Tools project. Select a different directory."
            )
            QMessageBox.warning(self.iface.mainWindow(), self.tr("Warning"), msg)
            return

        try:
            backup_path = self.prj_manager.backup_project(Path(backup_dir))
        except Exception as e:
            err_msg = self.tr("Error during project backup:")
            self.log(f"{err_msg} {e}", log_level=2)
            self.log(traceback.format_exc(), log_level=2)
            QMessageBox.critical(self.iface.mainWindow(), self.tr("MzS Tools error"), f"{err_msg}\n{str(e)}")
            return

        if backup_path:
            msg = self.tr("Project backup created in:")
            self.log(f"{msg} {backup_path}", log_level=3, push=True, duration=10)

    @require_mzs_project
    def on_check_attachments_action(self):
        if self.dlg_manage_attachments is None:
            self.dlg_manage_attachments = DlgManageAttachments(self.iface.mainWindow())
        self.dlg_manage_attachments.exec()

    @require_mzs_project
    def on_edit_metadata_action(self):
        if self.dlg_metadata_edit is None:
            self.dlg_metadata_edit = DlgMetadataEdit(self.iface.mainWindow())

        result = self.dlg_metadata_edit.exec()
        if result:
            self.dlg_metadata_edit.save_data()

    def on_dependency_manager_action(self):
        """Open the dependency check dialog."""

        cdi_tabelle_model_file = "CdI_Tabelle_4.2.mdb"
        cdi_tabelle_path = DIR_PLUGIN_ROOT / "data" / cdi_tabelle_model_file
        result = check_mdb_connection(cdi_tabelle_path)

        check_msg = f"{'✅' if result['deps_ok'] else '❌'} " + self.tr("Python dependencies") + "\n"
        if result["deps_ok"]:
            check_msg += f"{'✅' if result['jvm_ok'] else '❌'} " + self.tr("Java JRE v. 11 or later") + "\n"
            if result["jvm_ok"]:
                check_msg += (
                    f"{'✅' if result['connected'] else '❌'} "
                    + self.tr("Connection to Access test database successful")
                    + "\n\n"
                )
        if not result["jvm_ok"]:
            check_msg += self.tr(
                "\n\nJava JRE (v. 11 or later) was not detected.\n"
                "If you are sure it is installed, try setting up the JAVA_HOME environment variable or set the installation folder in the plugin settings.\n"
                "Check the plugin documentation for more details.\n"
            )

        if result["connected"]:
            QMessageBox.information(
                self.iface.mainWindow(),
                self.tr("MzS Tools - Dependency Manager"),
                self.tr("All dependencies are installed and the connection to Access database is successful.\n\n")
                + check_msg,
            )
        else:
            QMessageBox.warning(
                self.iface.mainWindow(),
                self.tr("MzS Tools - Dependency Manager"),
                self.tr("Some dependencies are missing or the connection to Access database failed.\n\n") + check_msg,
            )

        if not result["deps_ok"]:
            self.dependency_manager.install_python_dependencies(interactive=True)

    def on_help_action(self):
        if self.dlg_plugin_info is None:
            self.dlg_plugin_info = DlgPluginInfo(self.iface.mainWindow())
        self.dlg_plugin_info.exec()

    # end action callbacks ----------------------------------------------------

    def check_project(self):
        """
        Initialize the MzSProjectManager and return immediately if the project is not a MzSTools project.
        If the project is a MzSTools project:
        - check if the project is outdated and ask the user to start the update process
        - report any issues in the project structure
        - connect editing signals to automatically set cross-layer no-overlap rules
        """
        # initialize the project manager
        self.prj_manager.init_manager()

        is_active_project = self.prj_manager.is_mzs_project and not self.prj_manager.project_updateable
        self.enable_plugin_actions(is_active_project)

        # let the survey dashboard enable/disable itself (also when the project is not an MzS project)
        if self.dock_survey_dashboard is not None:
            self.dock_survey_dashboard.on_project_changed()
            if not is_active_project:
                # its action is now disabled: close the dock instead of leaving it open and unusable
                self.dock_survey_dashboard.setUserVisible(False)
                self.survey_dashboard_action.setChecked(False)

        # same for the project dashboard
        if self.dock_project_dashboard is not None:
            self.dock_project_dashboard.on_project_changed()
            if not is_active_project:
                self.dock_project_dashboard.setUserVisible(False)
                self.project_dashboard_action.setChecked(False)

        if not self.prj_manager.is_mzs_project:
            return

        if self.prj_manager.project_updateable:
            # delay the display of the message box until the project is fully loaded
            self.update_dialog_timer.start()
            return

        # deferred: the issues are reported once the projectRead handler has returned
        self.issues_report_timer.start()
        self.prj_manager.connect_editing_signals()

    def _on_project_cleared(self):
        """Disable the project actions when the project is closed or replaced by another one.

        check_project() enables them again once a project has been read.
        """
        self.update_dialog_timer.stop()
        self.issues_report_timer.stop()
        self.enable_plugin_actions(False)
        self._remove_update_message()
        self._remove_issues_message()
        # the survey report dialog reads the project database, which is gone with the project
        if self.dlg_survey_report is not None:
            self.dlg_survey_report.close()
        # the MS3 planning dialog reads the project database, which is gone with the project
        if self.dlg_ms3_planning is not None:
            self.dlg_ms3_planning.close()

    def _remove_update_message(self):
        """Remove the message bar item with the "Update project" button, if it is still shown."""
        remove_message_bar_item(self.iface.messageBar(), self.update_message)
        self.update_message = None

    def show_project_update_dialog(self):
        """Display the project update confirmation dialog after a delay to ensure project is fully loaded."""
        old_version = self.prj_manager.project_version
        # the project may have been closed or changed while waiting
        if not self.prj_manager.project_updateable or old_version is None:
            return
        msg_box = QMessageBox()
        msg_box.setIcon(QMessageBox.Icon.Question)
        msg_box.setWindowTitle(self.tr("MzS Tools - Project Update"))
        msg_upd1 = self.tr("The project will be updated from version")
        msg_upd2 = self.tr("to version")
        msg_box.setText(f"{msg_upd1} {self.prj_manager.project_version} {msg_upd2} {__version__}.")
        msg_box.setInformativeText(self.tr("Do you want to proceed?"))
        # Build changelog entries from applicable migration steps
        applicable_steps = get_applicable_migration_steps(old_version)
        if applicable_steps:
            changelog_lines = [self.tr("Changes to be applied:")]
            if is_version_older(old_version, "2.0.0"):
                changelog_lines.append(self.tr("  Project version < 2.0.0 will be completely cleared and rebuilt!"))
            for step in applicable_steps:
                changelog_lines.append(f"  [{step.version}] {step.description}")
            changelog = "\n".join(changelog_lines) + "\n\n"
        else:
            changelog = ""

        msg_box.setDetailedText(
            changelog
            + self.tr(
                "It is possible to cancel the update process and continue using the current project version, "
                "but it is highly recommended to proceed with the update to avoid possible issues.\n"
                "The QGIS project content (layers, styles, symbols, print layout) will be updated to the latest plugin version.\n"
                "The database will be updated if necessary but all data will be preserved.\n"
                "The current project will be saved in a backup directory before the update."
            )
        )
        # Build flags incrementally to satisfy Pylance
        buttons = QMessageBox.StandardButtons()
        buttons |= QMessageBox.StandardButton.Yes
        buttons |= QMessageBox.StandardButton.No
        msg_box.setStandardButtons(buttons)
        msg_box.setDefaultButton(QMessageBox.StandardButton.Yes)

        response = msg_box.exec()
        if response == QMessageBox.StandardButton.Yes:
            self.update_current_project()
        else:
            msg = self.tr(
                "Project update cancelled! Most of the plugin functionality will be disabled until the project is updated. "
                "It is highly recommended to update the project to avoid possible issues."
            )
            self._remove_update_message()
            self.update_message = self.log(
                msg,
                log_level=1,
                push=True,
                duration=0,
                button=True,
                button_text=self.tr("Update project"),
                button_connect=self.update_current_project,
            )

    def _remove_issues_message(self):
        """Remove the message bar item with the "Show issues" button, if it is still shown."""
        remove_message_bar_item(self.iface.messageBar(), self.issues_message)
        self.issues_message = None

    def report_project_issues(self):
        issues = self.prj_manager.project_issues
        if not issues:
            return
        self._remove_issues_message()
        lines = "\n".join(f"- [{i.check_id} {i.code}] {i.message}" for i in issues)
        self.log(f"Project structure issues:\n{lines}", log_level=1)
        self.issues_message = self.log(
            self.tr("Issues found in the project structure: {0}").format(len(issues)),
            log_level=1,
            push=True,
            duration=0,
            button=True,
            button_text=self.tr("Show issues"),
            button_connect=self.show_project_issues,
        )

    def show_project_issues(self):
        """Open the project dashboard on its project structure checks."""
        self._remove_issues_message()
        self._show_project_dashboard()
        if self.dock_project_dashboard is not None:
            self.dock_project_dashboard.show_check_category("project")

    def update_current_project(self):
        if not self.prj_manager.is_mzs_project or not self.prj_manager.project_updateable:
            return
        self.log("Starting project update process.", log_level=1)
        self._remove_update_message()

        backup_path = None
        try:
            backup_path = self.prj_manager.backup_project()
            self.prj_manager.update_db()
            if not self.prj_manager.update_project():
                # update the detected project version and re-enable the plugin actions (a reloaded project is
                # checked by check_project() through projectRead)
                self.check_project()
        except Exception as e:
            err_msg = self.tr("An error occurred during project update.")
            self.log(f"{err_msg} {e}", log_level=2)
            self.log(traceback.format_exc(), log_level=2)
            details = f"{err_msg}\n\n{str(e)}"
            if backup_path is not None:
                backup_msg = self.tr("You can can find a backup of the project in: ") + "\n\n" + str(backup_path)
                details = f"{details}\n\n{backup_msg}"
            QMessageBox.critical(self.iface.mainWindow(), self.tr("MzS Tools error"), details)
            return

    # timer slots: the target methods are looked up when the timers fire (they can be replaced, e.g. in tests)
    def _on_update_dialog_timeout(self):
        self.show_project_update_dialog()

    def _on_issues_report_timeout(self):
        self.report_project_issues()

    def _show_missing_dependencies_dialog(self) -> bool:
        """Show a dialog informing the user about missing dependencies.
        Returns True if the user wants to proceed despite missing dependencies, False otherwise.
        """
        reply = QMessageBox.question(
            self.iface.mainWindow(),
            self.tr("MzS Tools"),
            self.tr(
                "Python dependencies for Access database support are missing.\n\n"
                "You can install them using the 'Manage Python Dependencies' tool.\n\n"
                "Note: You will also need Java JRE installed on your system for Access database support. Refer to the documentation for details.\n\n"
                "Are you sure you want to proceed?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,  # type: ignore
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def tr(self, message):
        return QCoreApplication.translate("MzSTools", message)
