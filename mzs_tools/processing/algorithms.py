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

from pathlib import Path

from packaging.version import parse as parse_version
from qgis.core import (
    Qgis,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputFile,
    QgsProcessingOutputFolder,
    QgsProcessingOutputNumber,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterCrs,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterFile,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)
from qgis.PyQt.QtCore import QCoreApplication

from ..__about__ import __base_version__
from ..core.db_manager import DatabaseManager
from ..core.ms3_planning.model import (
    TOTAL_REFERENCE,
    PlanningArea,
    PlanningCanceled,
    PlanningError,
    PlanningOutputOptions,
    PlanningParams,
    parse_types,
    union_area,
)
from ..core.ms3_planning.planning import run_planning
from ..core.ms3_planning.project_layers import remove_gpkg_layers, style_and_save
from ..core.ms3_planning.reader import read_crs
from ..core.polygon_cleaner import (
    CleanerCanceled,
    CleanerError,
    CleanerParams,
    build_edits,
    change_areas,
    clean_polygons,
    format_summary,
)
from ..core.survey_report.reader import SurveyReportError
from ..core.survey_report.report import SurveyReportOptions, generate_survey_report
from ..core.survey_report.texts import format_note
from ..plugin_utils.qt_compat import QVariantCompat
from .project_update import (
    UPDATE_STATUS_SKIPPED,
    UPDATE_STATUS_UP_TO_DATE,
    UPDATE_STATUS_UPDATED,
    find_mzs_projects,
    read_project_version,
    update_project_file,
)
from .standard_project_export import (
    EXPORT_STATUS_EXPORTED,
    EXPORT_STATUS_SKIPPED,
    INDAGINI_FORMATS,
    check_mdb_available,
    export_project_to_standard,
)
from .standard_project_import import (
    IMPORT_STATUS_CREATED,
    IMPORT_STATUS_SKIPPED,
    INDAGINI_SOURCES,
    find_standard_projects,
    import_standard_project,
    load_comuni_names,
)
from .task_runner import ProcessingCanceled

# QGIS 3 / QGIS 4 compatibility (scoped enums first)
try:
    SRC_POLYGON = Qgis.ProcessingSourceType.VectorPolygon
except AttributeError:
    SRC_POLYGON = QgsProcessing.SourceType.TypeVectorPolygon

try:
    NUM_DOUBLE = Qgis.ProcessingNumberParameterType.Double
except AttributeError:
    NUM_DOUBLE = QgsProcessingParameterNumber.Type.Double


class _MzSToolsAlgorithmBase(QgsProcessingAlgorithm):
    def flags(self):
        # the algorithms write QGIS projects, layouts and images: they must run on the main thread
        return super().flags() | QgsProcessingAlgorithm.Flag.FlagNoThreading

    def createInstance(self):
        return self.__class__()

    def tr(self, message: str) -> str:
        # pylupdate5 files self.tr() calls under the class that contains them: strings defined in the
        # base classes are looked up through the MRO
        for cls in type(self).__mro__:
            translated = QCoreApplication.translate(cls.__name__, message)
            if translated != message:
                return translated
        return message

    def _add_output_folder_parameter(self, description: str):
        # a destination parameter also adds the OUTPUT_FOLDER output, so that algorithms can be chained in models
        self.addParameter(QgsProcessingParameterFolderDestination("OUTPUT_FOLDER", description))

    def _output_folder(self, parameters, context) -> Path:
        # QGIS does not create the destination folder (e.g. a temporary one)
        folder = Path(self.parameterAsFileOutput(parameters, "OUTPUT_FOLDER", context))
        folder.mkdir(parents=True, exist_ok=True)
        return folder


class _MzSProjectUpdateAlgorithmBase(_MzSToolsAlgorithmBase):
    def group(self):
        return self.tr("Project management")

    def groupId(self):
        return "project_management"

    def _add_backup_parameter(self):
        self.addParameter(
            QgsProcessingParameterBoolean(
                "BACKUP", self.tr("Create a backup copy of the project before updating"), defaultValue=True
            )
        )

    def _common_help(self) -> str:
        return self.tr(
            "Before updating, a backup folder named <project>_backup_v<version>_<timestamp> is created next to each "
            "project. Projects older than 2.0.0 are skipped and must be updated by opening them in QGIS. "
            "The project currently open in QGIS is skipped."
        )


class UpdateProjectAlgorithm(_MzSProjectUpdateAlgorithmBase):
    def name(self):
        return "update_project"

    def displayName(self):
        return self.tr("Update MzS Tools project")

    def shortHelpString(self):
        return (
            self.tr(
                "Update a MzS Tools project (progetto_MS.qgz) to the current plugin version. "
                "Use batch mode to update several projects."
            )
            + " "
            + self._common_help()
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT",
                self.tr("MzS Tools project file (progetto_MS.qgz)"),
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="QGIS project (*.qgz *.qgs)",
            )
        )
        self._add_backup_parameter()
        self.addOutput(QgsProcessingOutputString("STATUS", self.tr("Update status")))
        self.addOutput(QgsProcessingOutputString("FROM_VERSION", self.tr("Project version before the update")))
        self.addOutput(QgsProcessingOutputString("TO_VERSION", self.tr("Project version after the update")))
        self.addOutput(QgsProcessingOutputString("BACKUP_PATH", self.tr("Backup folder")))
        self.addOutput(QgsProcessingOutputFolder("OUTPUT_FOLDER", self.tr("Project folder")))

    def processAlgorithm(self, parameters, context, feedback):
        project_file = Path(self.parameterAsFile(parameters, "INPUT", context))
        backup = self.parameterAsBoolean(parameters, "BACKUP", context)

        # failures propagate as QgsProcessingException
        result = update_project_file(project_file, backup, feedback)
        if result.status == UPDATE_STATUS_SKIPPED:
            feedback.reportError(result.message, fatalError=False)
        else:
            feedback.pushInfo(result.message)

        return {
            "STATUS": result.status,
            "FROM_VERSION": result.from_version,
            "TO_VERSION": result.to_version,
            "BACKUP_PATH": str(result.backup_path) if result.backup_path else "",
            "OUTPUT_FOLDER": str(project_file.parent),
        }


class UpdateProjectsInFolderAlgorithm(_MzSProjectUpdateAlgorithmBase):
    def name(self):
        return "update_projects_in_folder"

    def displayName(self):
        return self.tr("Update MzS Tools projects in folder")

    def shortHelpString(self):
        return (
            self.tr(
                "Recursively scan a folder for MzS Tools projects and update each of them to the current plugin "
                "version. Backup folders created by previous updates are ignored."
            )
            + " "
            + self._common_help()
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT_FOLDER",
                self.tr("Root folder to scan for MzS Tools projects"),
                behavior=QgsProcessingParameterFile.Behavior.Folder,
            )
        )
        self._add_backup_parameter()
        self.addOutput(QgsProcessingOutputNumber("UPDATED_COUNT", self.tr("Updated projects")))
        self.addOutput(QgsProcessingOutputNumber("UP_TO_DATE_COUNT", self.tr("Projects already up to date")))
        self.addOutput(QgsProcessingOutputNumber("SKIPPED_COUNT", self.tr("Skipped projects")))
        self.addOutput(QgsProcessingOutputNumber("FAILED_COUNT", self.tr("Failed projects")))
        self.addOutput(QgsProcessingOutputString("FAILED_PROJECTS", self.tr("Failed project files")))
        self.addOutput(QgsProcessingOutputFolder("OUTPUT_FOLDER", self.tr("Scanned folder")))

    def processAlgorithm(self, parameters, context, feedback):
        folder = Path(self.parameterAsFile(parameters, "INPUT_FOLDER", context))
        backup = self.parameterAsBoolean(parameters, "BACKUP", context)

        counts = {UPDATE_STATUS_UPDATED: 0, UPDATE_STATUS_UP_TO_DATE: 0, UPDATE_STATUS_SKIPPED: 0}
        failed: list[str] = []

        # collected before any update, so that backups created during this run are never visited
        projects = find_mzs_projects(folder)
        if not projects:
            feedback.pushWarning(self.tr("No MzS Tools projects found."))

        for i, p in enumerate(projects):
            if feedback.isCanceled():
                break
            feedback.pushInfo(f"[{i + 1}/{len(projects)}] {p}")
            try:
                result = update_project_file(p, backup, feedback)
            except Exception as e:
                failed.append(str(p))
                feedback.reportError(f"{p}: {e}", fatalError=False)
            else:
                counts[result.status] += 1
                if result.status == UPDATE_STATUS_SKIPPED:
                    feedback.reportError(f"{p}: {result.message}", fatalError=False)
                else:
                    feedback.pushInfo(result.message)
            feedback.setProgress(100 * (i + 1) / len(projects))

        if projects:
            feedback.pushInfo(
                self.tr("Updated: {0}, already up to date: {1}, skipped: {2}, failed: {3}").format(
                    counts[UPDATE_STATUS_UPDATED],
                    counts[UPDATE_STATUS_UP_TO_DATE],
                    counts[UPDATE_STATUS_SKIPPED],
                    len(failed),
                )
            )

        return {
            "UPDATED_COUNT": counts[UPDATE_STATUS_UPDATED],
            "UP_TO_DATE_COUNT": counts[UPDATE_STATUS_UP_TO_DATE],
            "SKIPPED_COUNT": counts[UPDATE_STATUS_SKIPPED],
            "FAILED_COUNT": len(failed),
            "FAILED_PROJECTS": "\n".join(failed),
            "OUTPUT_FOLDER": str(folder),
        }


class _StandardProjectImportAlgorithmBase(_MzSToolsAlgorithmBase):
    def group(self):
        return self.tr("Standard project import")

    def groupId(self):
        return "standard_project_import"

    def _add_common_parameters(self):
        self._add_output_folder_parameter(self.tr("Output folder for the new MzS Tools projects"))
        self.addParameter(
            QgsProcessingParameterEnum(
                "INDAGINI_SOURCE",
                self.tr("Survey data source"),
                options=[
                    self.tr("Auto (SQLite, then Access, then CSV)"),
                    "SQLite (CdI_Tabelle.sqlite)",
                    "Access (CdI_Tabelle.mdb)",
                    "CSV",
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                "MDB_PASSWORD", self.tr("Access database password"), defaultValue="", optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterString("STUDY_AUTHOR", self.tr("Study author"), defaultValue="", optional=True)
        )
        self.addParameter(
            QgsProcessingParameterString("AUTHOR_EMAIL", self.tr("Author email"), defaultValue="", optional=True)
        )

    def _common_parameter_values(self, parameters, context) -> dict:
        return {
            "indagini_source": INDAGINI_SOURCES[self.parameterAsEnum(parameters, "INDAGINI_SOURCE", context)],
            "mdb_password": self.parameterAsString(parameters, "MDB_PASSWORD", context) or None,
            "study_author": self.parameterAsString(parameters, "STUDY_AUTHOR", context) or None,
            "author_email": self.parameterAsString(parameters, "AUTHOR_EMAIL", context) or None,
        }

    def _common_help(self) -> str:
        return self.tr(
            "The new project is named <ISTAT code>_<Comune>: if a folder with that name already exists in the output "
            "folder, the standard project is skipped. All the shapefiles and survey sites found are imported. "
            "Importing survey data from the Access database (CdI_Tabelle.mdb) requires Java and the MzS Tools Python "
            "dependencies. If the data import fails, the created project is kept and the import log is saved in its "
            "Allegati/log folder."
        )


class ImportStandardProjectAlgorithm(_StandardProjectImportAlgorithmBase):
    def name(self):
        return "import_standard_project"

    def displayName(self):
        return self.tr("Create MzS Tools project from standard project")

    def shortHelpString(self):
        return (
            self.tr(
                "Create a new MzS Tools project from a standard SM project (shapefiles and CdI_Tabelle survey data). "
                "The ISTAT code is detected from the survey site IDs, unless set explicitly. "
                "Use batch mode to import several projects."
            )
            + " "
            + self._common_help()
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT_FOLDER", self.tr("Standard project folder"), behavior=QgsProcessingParameterFile.Behavior.Folder
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                "COD_ISTAT",
                self.tr("ISTAT code of the municipality (empty: detect from the survey sites)"),
                defaultValue="",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFile(
                "CSV_FOLDER",
                self.tr("Folder with the survey data CSV files (empty: 'CSV' subfolder of the standard project)"),
                behavior=QgsProcessingParameterFile.Behavior.Folder,
                optional=True,
            )
        )
        self._add_common_parameters()
        self.addOutput(QgsProcessingOutputString("STATUS", self.tr("Import status")))
        self.addOutput(QgsProcessingOutputString("PROJECT_PATH", self.tr("New project folder")))
        self.addOutput(QgsProcessingOutputString("COD_ISTAT", self.tr("ISTAT code")))
        self.addOutput(QgsProcessingOutputString("INDAGINI_SOURCE", self.tr("Survey data source")))
        self.addOutput(QgsProcessingOutputString("LOG_FILE", self.tr("Import log file")))

    def processAlgorithm(self, parameters, context, feedback):
        csv_folder = self.parameterAsFile(parameters, "CSV_FOLDER", context)
        output_folder = self._output_folder(parameters, context)

        # failures propagate as QgsProcessingException
        result = import_standard_project(
            Path(self.parameterAsFile(parameters, "INPUT_FOLDER", context)),
            output_folder,
            cod_istat=self.parameterAsString(parameters, "COD_ISTAT", context) or None,
            csv_dir=Path(csv_folder) if csv_folder else None,
            comuni_names=load_comuni_names(),
            feedback=feedback,
            **self._common_parameter_values(parameters, context),
        )
        if result.status == IMPORT_STATUS_SKIPPED:
            feedback.reportError(result.message, fatalError=False)
        else:
            feedback.pushInfo(result.message)

        return {
            "STATUS": result.status,
            "PROJECT_PATH": str(result.project_path) if result.project_path else "",
            "COD_ISTAT": result.cod_istat,
            "INDAGINI_SOURCE": result.indagini_source,
            "LOG_FILE": str(result.log_file) if result.log_file else "",
            "OUTPUT_FOLDER": str(output_folder),
        }


class ImportStandardProjectsInFolderAlgorithm(_StandardProjectImportAlgorithmBase):
    def name(self):
        return "import_standard_projects_in_folder"

    def displayName(self):
        return self.tr("Create MzS Tools projects from standard projects in folder")

    def shortHelpString(self):
        return (
            self.tr(
                "Recursively scan a folder for standard SM projects (folders containing an 'Indagini' subfolder) and "
                "create a new MzS Tools project from each of them. The ISTAT code is detected from the survey site "
                "IDs and the survey data CSV files are searched in the 'CSV' subfolder of each standard project. "
                "The output folder and MzS Tools projects are not scanned."
            )
            + " "
            + self._common_help()
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT_FOLDER",
                self.tr("Root folder to scan for standard projects"),
                behavior=QgsProcessingParameterFile.Behavior.Folder,
            )
        )
        self._add_common_parameters()
        self.addOutput(QgsProcessingOutputNumber("CREATED_COUNT", self.tr("Created projects")))
        self.addOutput(QgsProcessingOutputNumber("SKIPPED_COUNT", self.tr("Skipped projects")))
        self.addOutput(QgsProcessingOutputNumber("FAILED_COUNT", self.tr("Failed projects")))
        self.addOutput(QgsProcessingOutputString("CREATED_PROJECTS", self.tr("New project folders")))
        self.addOutput(QgsProcessingOutputString("FAILED_PROJECTS", self.tr("Failed standard project folders")))

    def processAlgorithm(self, parameters, context, feedback):
        folder = Path(self.parameterAsFile(parameters, "INPUT_FOLDER", context))
        output_folder = self._output_folder(parameters, context)
        common_values = self._common_parameter_values(parameters, context)

        created: list[str] = []
        skipped = 0
        failed: list[str] = []

        # collected before any creation, so that the new projects are never visited
        projects = find_standard_projects(folder, exclude=output_folder)
        if not projects:
            feedback.pushWarning(self.tr("No standard projects found."))

        comuni_names = load_comuni_names()
        for i, p in enumerate(projects):
            if feedback.isCanceled():
                break
            feedback.pushInfo(f"[{i + 1}/{len(projects)}] {p}")
            try:
                result = import_standard_project(
                    p,
                    output_folder,
                    cod_istat=None,
                    csv_dir=None,
                    comuni_names=comuni_names,
                    feedback=feedback,
                    progress_range=(100 * i / len(projects), 100 * (i + 1) / len(projects)),
                    **common_values,
                )
            except ProcessingCanceled:
                feedback.pushWarning(self.tr("Canceled while processing: {0}").format(p))
                break
            except Exception as e:
                failed.append(str(p))
                feedback.reportError(f"{p}: {e}", fatalError=False)
            else:
                if result.status == IMPORT_STATUS_CREATED:
                    created.append(str(result.project_path))
                    feedback.pushInfo(result.message)
                else:
                    skipped += 1
                    feedback.reportError(f"{p}: {result.message}", fatalError=False)
            feedback.setProgress(100 * (i + 1) / len(projects))

        if projects:
            feedback.pushInfo(
                self.tr("Created: {0}, skipped: {1}, failed: {2}").format(len(created), skipped, len(failed))
            )

        return {
            "CREATED_COUNT": len(created),
            "SKIPPED_COUNT": skipped,
            "FAILED_COUNT": len(failed),
            "CREATED_PROJECTS": "\n".join(created),
            "FAILED_PROJECTS": "\n".join(failed),
            "OUTPUT_FOLDER": str(output_folder),
        }


class _StandardProjectExportAlgorithmBase(_MzSToolsAlgorithmBase):
    def group(self):
        return self.tr("Standard project export")

    def groupId(self):
        return "standard_project_export"

    def _add_common_parameters(self):
        self._add_output_folder_parameter(self.tr("Output folder for the exported standard projects"))
        self.addParameter(
            QgsProcessingParameterEnum(
                "OUTPUT_FORMAT",
                self.tr("Survey data output format"),
                options=["SQLite (CdI_Tabelle.sqlite)", "Access (CdI_Tabelle.mdb)"],
                defaultValue=0,
            )
        )

    def _indagini_format(self, parameters, context) -> str:
        fmt = INDAGINI_FORMATS[self.parameterAsEnum(parameters, "OUTPUT_FORMAT", context)]
        if fmt == "mdb":
            # raises before anything is written
            check_mdb_available()
        return fmt

    def _common_help(self) -> str:
        return self.tr(
            "The project is exported in a folder named <ISTAT code>_<Comune>_S42_Shapefile inside the output folder "
            "(a timestamp is appended if the folder already exists), with the shapefiles, the CdI_Tabelle survey "
            "database and the attachments required by the SM Standards. Projects that must be updated to the current "
            "MzS Tools version are skipped. Exporting survey data to the Access database (CdI_Tabelle.mdb) requires "
            "Java and the MzS Tools Python dependencies. The export log is saved in the Allegati/log folder of each "
            "project."
        )


class ExportProjectToStandardAlgorithm(_StandardProjectExportAlgorithmBase):
    def name(self):
        return "export_project_to_standard"

    def displayName(self):
        return self.tr("Export MzS Tools project to standard project")

    def shortHelpString(self):
        return (
            self.tr(
                "Export a MzS Tools project (progetto_MS.qgz) to the standard SM project structure. "
                "Use batch mode to export several projects."
            )
            + " "
            + self._common_help()
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT",
                self.tr("MzS Tools project file (progetto_MS.qgz)"),
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="QGIS project (*.qgz *.qgs)",
            )
        )
        self._add_common_parameters()
        self.addOutput(QgsProcessingOutputString("STATUS", self.tr("Export status")))
        self.addOutput(QgsProcessingOutputString("EXPORT_PATH", self.tr("Exported standard project folder")))
        self.addOutput(QgsProcessingOutputString("COD_ISTAT", self.tr("ISTAT code")))
        self.addOutput(QgsProcessingOutputString("LOG_FILE", self.tr("Export log file")))

    def processAlgorithm(self, parameters, context, feedback):
        fmt = self._indagini_format(parameters, context)
        output_folder = self._output_folder(parameters, context)

        # failures propagate as QgsProcessingException
        result = export_project_to_standard(
            Path(self.parameterAsFile(parameters, "INPUT", context)),
            output_folder,
            indagini_format=fmt,
            feedback=feedback,
        )
        if result.status == EXPORT_STATUS_SKIPPED:
            feedback.reportError(result.message, fatalError=False)
        else:
            feedback.pushInfo(result.message)

        return {
            "STATUS": result.status,
            "EXPORT_PATH": str(result.export_path) if result.export_path else "",
            "COD_ISTAT": result.cod_istat,
            "LOG_FILE": str(result.log_file) if result.log_file else "",
            "OUTPUT_FOLDER": str(output_folder),
        }


class ExportProjectsInFolderToStandardAlgorithm(_StandardProjectExportAlgorithmBase):
    def name(self):
        return "export_projects_in_folder_to_standard"

    def displayName(self):
        return self.tr("Export MzS Tools projects in folder to standard projects")

    def shortHelpString(self):
        return (
            self.tr(
                "Recursively scan a folder for MzS Tools projects and export each of them to the standard SM project "
                "structure. Backup folders created by project updates are ignored."
            )
            + " "
            + self._common_help()
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT_FOLDER",
                self.tr("Root folder to scan for MzS Tools projects"),
                behavior=QgsProcessingParameterFile.Behavior.Folder,
            )
        )
        self._add_common_parameters()
        self.addOutput(QgsProcessingOutputNumber("EXPORTED_COUNT", self.tr("Exported projects")))
        self.addOutput(QgsProcessingOutputNumber("SKIPPED_COUNT", self.tr("Skipped projects")))
        self.addOutput(QgsProcessingOutputNumber("FAILED_COUNT", self.tr("Failed projects")))
        self.addOutput(QgsProcessingOutputString("EXPORTED_PATHS", self.tr("Exported standard project folders")))
        self.addOutput(QgsProcessingOutputString("FAILED_PROJECTS", self.tr("Failed project files")))

    def processAlgorithm(self, parameters, context, feedback):
        folder = Path(self.parameterAsFile(parameters, "INPUT_FOLDER", context))
        fmt = self._indagini_format(parameters, context)
        output_folder = self._output_folder(parameters, context)

        exported: list[str] = []
        skipped = 0
        failed: list[str] = []

        # the exported standard projects contain no progetto_MS.qgz, so the output folder needs no exclusion
        projects = find_mzs_projects(folder)
        if not projects:
            feedback.pushWarning(self.tr("No MzS Tools projects found."))

        for i, p in enumerate(projects):
            if feedback.isCanceled():
                break
            feedback.pushInfo(f"[{i + 1}/{len(projects)}] {p}")
            try:
                result = export_project_to_standard(
                    p,
                    output_folder,
                    indagini_format=fmt,
                    feedback=feedback,
                    progress_range=(100 * i / len(projects), 100 * (i + 1) / len(projects)),
                )
            except ProcessingCanceled:
                feedback.pushWarning(self.tr("Canceled while processing: {0}").format(p))
                break
            except Exception as e:
                failed.append(str(p))
                feedback.reportError(f"{p}: {e}", fatalError=False)
            else:
                if result.status == EXPORT_STATUS_EXPORTED:
                    exported.append(str(result.export_path))
                    feedback.pushInfo(result.message)
                else:
                    skipped += 1
                    feedback.reportError(f"{p}: {result.message}", fatalError=False)
            feedback.setProgress(100 * (i + 1) / len(projects))

        if projects:
            feedback.pushInfo(
                self.tr("Exported: {0}, skipped: {1}, failed: {2}").format(len(exported), skipped, len(failed))
            )

        return {
            "EXPORTED_COUNT": len(exported),
            "SKIPPED_COUNT": skipped,
            "FAILED_COUNT": len(failed),
            "EXPORTED_PATHS": "\n".join(exported),
            "FAILED_PROJECTS": "\n".join(failed),
            "OUTPUT_FOLDER": str(output_folder),
        }


class SurveyReportAlgorithm(_MzSToolsAlgorithmBase):
    def name(self):
        return "survey_report"

    def displayName(self):
        return self.tr("Survey report (tables, charts and stratigraphic columns)")

    def group(self):
        return self.tr("Surveys")

    def groupId(self):
        return "surveys"

    def shortHelpString(self):
        return self.tr(
            "Read the surveys of the chosen tipo_ind (point and linear) from the survey database of the project "
            "and export them to a web page report (.html) with filterable tables and charts.<br>"
            "Report sections: Data (one record per parameter value), Survey summary, Charts and, for lithologies, "
            "Identical columns (surveys with the same sequence of layers and contacts within the chosen tolerance, "
            "from 0 to 5 m) and Lithology legend. For tipo_ind = SMS the 'SMS per Tipo_z' section groups the "
            "surveys by the Tipo_z of stab_l1 and flags the surplus ones (only one SMS must remain for each Tipo_z: "
            "the one reaching the bedrock is kept and, if equal, the deepest one). The NTC 2018 section reports "
            "the equivalent shear wave velocity Vs,eq and the subsoil category of each Tipo_z: the E category "
            "applies when Vs,eq < 360 m/s and the bedrock (Vs >= 800 m/s) is within 30 m.<br>"
            "The chart depends on the data: lithology (parameter L) = coloured stratigraphic column; numeric "
            "parameters with depth (e.g. VS, SPT) = stepped value/depth profile; values without depth (e.g. FR of "
            "HVSR) = bars per survey. The 'Checks' column reports gaps, overlaps and inconsistencies.<br>"
            "If a folder is chosen, the drawing of each stratigraphic column (with colours, patterns, Tipo_z and "
            "wavy base) is also saved as a vector PDF and a PNG (sms_stratigrafia_mops_NNNN.pdf/.png, with "
            "NNNN = Tipo_z: one file per Tipo_z, for the SMS to keep).<br>"
            "The database is opened read-only."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT",
                self.tr("MzS Tools project file (progetto_MS.qgz)"),
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="QGIS project (*.qgz *.qgs)",
            )
        )
        self.addParameter(
            QgsProcessingParameterString("SURVEY_TYPE", self.tr("Survey type (tipo_ind)"), defaultValue="SMS")
        )
        self.addParameter(
            QgsProcessingParameterString(
                "PARAMETER", self.tr("Parameter code (empty = all the parameters)"), optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                "COMMON_SCALE", self.tr("Common depth scale for all the charts"), defaultValue=False
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "IDENTICAL_TOLERANCE",
                self.tr("Tolerance for identical stratigraphic columns (m)"),
                type=NUM_DOUBLE,
                defaultValue=0.0,
                minValue=0.0,
                maxValue=5.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                "COLUMNS_FOLDER",
                self.tr("Folder for the PDF and PNG drawings of the stratigraphic columns"),
                optional=True,
                createByDefault=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterFileDestination("OUTPUT", self.tr("HTML report"), fileFilter="HTML (*.html)")
        )
        self.addOutput(QgsProcessingOutputNumber("SURVEYS", self.tr("Number of surveys")))
        self.addOutput(QgsProcessingOutputNumber("ANOMALIES", self.tr("Number of anomalies")))

    def processAlgorithm(self, parameters, context, feedback):
        project_dir = Path(self.parameterAsFile(parameters, "INPUT", context)).resolve().parent
        db_path = project_dir / "db" / "indagini.sqlite"
        if not db_path.is_file():
            raise QgsProcessingException(self.tr("Not an MzS Tools project (db/indagini.sqlite not found)."))

        _version, parsed = read_project_version(project_dir)
        if parsed < parse_version(__base_version__):
            raise QgsProcessingException(
                self.tr(
                    "The project must be updated to the current MzS Tools version before creating the report: use "
                    "the 'Update MzS Tools project' algorithm."
                )
            )

        columns_folder = None
        # some QGIS versions return a temporary path for an optional destination left unset
        if parameters.get("COLUMNS_FOLDER"):
            columns_folder = Path(self.parameterAsFileOutput(parameters, "COLUMNS_FOLDER", context))
            columns_folder.mkdir(parents=True, exist_ok=True)

        options = SurveyReportOptions(
            survey_type=self.parameterAsString(parameters, "SURVEY_TYPE", context).strip(),
            html_path=Path(self.parameterAsFileOutput(parameters, "OUTPUT", context)),
            param_filter=self.parameterAsString(parameters, "PARAMETER", context).strip() or None,
            common_scale=self.parameterAsBoolean(parameters, "COMMON_SCALE", context),
            identical_tolerance=self.parameterAsDouble(parameters, "IDENTICAL_TOLERANCE", context),
            columns_folder=columns_folder,
        )

        db = DatabaseManager(db_path)
        if not db.connect():
            raise QgsProcessingException(self.tr("Cannot connect to the project database."))
        try:
            result = generate_survey_report(db, options)
        except SurveyReportError as e:
            raise QgsProcessingException(format_note(e.note)) from e
        finally:
            db.disconnect()

        for message in result.messages:
            feedback.pushInfo(message)
        if result.anomalies:
            feedback.reportError(
                self.tr("{0} anomalies found in the surveys (see the 'Checks' column of the report).").format(
                    result.anomalies
                ),
                fatalError=False,
            )

        return {
            "OUTPUT": str(result.html_path),
            "COLUMNS_FOLDER": str(columns_folder) if columns_folder else "",
            "SURVEYS": result.surveys,
            "ANOMALIES": result.anomalies,
        }


class MS3SurveyPlanningAlgorithm(_MzSToolsAlgorithmBase):
    ZONE_LEVELS = ("l1", "l23")
    MISSING_QUALITY_VALUES = (3, 2, 1, None)

    def name(self):
        return "ms3_survey_planning"

    def displayName(self):
        return self.tr("MS3 survey planning (control points)")

    def group(self):
        return self.tr("Surveys")

    def groupId(self):
        return "surveys"

    def shortHelpString(self):
        return self.tr(
            "Analyse the existing surveys of the project and locate the gaps for the Level 3 Seismic Microzonation "
            "(MS3) investigation campaign, with the Control Point (CP) approach of Porchia et al. (2026).<br>"
            "Module 1 completes the point and linear surveys with quality (worst attend_mis) and zone (stable, "
            "unstable or none). Module 2 builds the CP network on the MS3 study area: type 1 and type 2 grids "
            "(cell sizes in the units of the project CRS, which must be projected) and, optionally, a type 3 CP in "
            "each zone polygon without grid CPs. Module 3 associates to each CP the surveys of the chosen types "
            "within the search radius, of the same zone type and of sufficient quality. Module 4 summarizes the "
            "counts for each zone (MOPS and unstable zones).<br>"
            "The results are written to a GeoPackage (CP, associated CP, completed surveys, zone reports, "
            "ms3_parametri table and one style for each count field), optionally to CSV files and to an HTML report "
            "next to the GeoPackage. If the algorithm runs in the QGIS interface with the project open, the "
            "layers of the GeoPackage already loaded are removed from the project before it is rewritten.<br>"
            "The survey database is opened read-only.<br>"
            "Algorithms: Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E., Ortolano, G., Catalano, S. "
            "(2026), Python modules for GIS-based planning of Level 3 Seismic Microzonation investigation "
            "campaigns, https://doi.org/10.5281/zenodo.18214590"
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFile(
                "INPUT",
                self.tr("MzS Tools project file (progetto_MS.qgz)"),
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="QGIS project (*.qgz *.qgs)",
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSource("AREA", self.tr("MS3 study area"), [SRC_POLYGON]))
        self.addParameter(
            QgsProcessingParameterEnum(
                "ZONE_LEVEL",
                self.tr("Zones to use"),
                options=[
                    self.tr("Level 1 (stab_l1 / instab_l1)"),
                    self.tr("Level 2-3 (stab_l23 / instab_l23)"),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "CELL1",
                self.tr("Type 1 CP grid cell size"),
                type=NUM_DOUBLE,
                defaultValue=1000.0,
                minValue=1.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "CELL2",
                self.tr("Type 2 CP grid cell size"),
                type=NUM_DOUBLE,
                defaultValue=500.0,
                minValue=1.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                "PC_IN_INSTAB", self.tr("Build the CPs also in the unstable zones"), defaultValue=False
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                "TYPE3", self.tr("Add a type 3 CP in each zone polygon without grid CPs"), defaultValue=True
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                "TYPES_PC1", self.tr("Survey types (tipo_ind) of the type 1 CPs"), defaultValue="S,SS,SC,DH,MASW"
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                "TYPES_PC2", self.tr("Survey types (tipo_ind) of the type 2 CPs"), defaultValue="HVSR"
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                "FILTER_QUALITY", self.tr("Use only the surveys of at least the chosen quality"), defaultValue=True
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                "MIN_QUALITY",
                self.tr("Minimum quality (attend_mis)"),
                options=[self.tr("1 - High"), self.tr("2 - Medium"), self.tr("3 - Low")],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                "MISSING_QUALITY",
                self.tr("Surveys without attend_mis"),
                options=[
                    self.tr("Treat as Low (3)"),
                    self.tr("Treat as Medium (2)"),
                    self.tr("Treat as High (1)"),
                    self.tr("Always exclude"),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                "RADIUS",
                self.tr("Search radius"),
                options=[self.tr("Half cell diagonal"), self.tr("Half cell side")],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "TOLERANCE",
                self.tr("Radius tolerance (multiplier)"),
                type=NUM_DOUBLE,
                defaultValue=1.05,
                minValue=1.0,
                maxValue=2.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                "SURVEYS_IN_INSTAB", self.tr("Consider also the surveys in the unstable zones"), defaultValue=False
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                "REFERENCE_TYPE",
                self.tr("Survey type used to colour the zones (TOT = total count)"),
                defaultValue="S",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean("CSV", self.tr("Also write the zone reports as CSV"), defaultValue=False)
        )
        self.addParameter(
            QgsProcessingParameterBoolean("HTML_REPORT", self.tr("Write the HTML report"), defaultValue=True)
        )
        self.addParameter(
            QgsProcessingParameterFileDestination("OUTPUT", self.tr("GeoPackage"), fileFilter="GeoPackage (*.gpkg)")
        )
        self.addOutput(QgsProcessingOutputFile("REPORT", self.tr("HTML report")))
        self.addOutput(QgsProcessingOutputNumber("PC1", self.tr("Number of type 1 associated CPs")))
        self.addOutput(QgsProcessingOutputNumber("PC1_UNCOVERED", self.tr("Number of type 1 CPs without surveys")))
        self.addOutput(QgsProcessingOutputNumber("PC2", self.tr("Number of type 2 associated CPs")))
        self.addOutput(QgsProcessingOutputNumber("PC2_UNCOVERED", self.tr("Number of type 2 CPs without surveys")))

    def processAlgorithm(self, parameters, context, feedback):
        project_dir = Path(self.parameterAsFile(parameters, "INPUT", context)).resolve().parent
        db_path = project_dir / "db" / "indagini.sqlite"
        if not db_path.is_file():
            raise QgsProcessingException(self.tr("Not an MzS Tools project (db/indagini.sqlite not found)."))

        _version, parsed = read_project_version(project_dir)
        if parsed < parse_version(__base_version__):
            raise QgsProcessingException(
                self.tr(
                    "The project must be updated to the current MzS Tools version before the survey planning: use "
                    "the 'Update MzS Tools project' algorithm."
                )
            )

        source = self.parameterAsSource(parameters, "AREA", context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, "AREA"))

        params = PlanningParams(
            zone_level=self.ZONE_LEVELS[self.parameterAsEnum(parameters, "ZONE_LEVEL", context)],
            cell1=self.parameterAsDouble(parameters, "CELL1", context),
            cell2=self.parameterAsDouble(parameters, "CELL2", context),
            pc_in_instab=self.parameterAsBoolean(parameters, "PC_IN_INSTAB", context),
            add_type3=self.parameterAsBoolean(parameters, "TYPE3", context),
            types_pc1=parse_types(self.parameterAsString(parameters, "TYPES_PC1", context)),
            types_pc2=parse_types(self.parameterAsString(parameters, "TYPES_PC2", context)),
            filter_quality=self.parameterAsBoolean(parameters, "FILTER_QUALITY", context),
            min_quality=self.parameterAsEnum(parameters, "MIN_QUALITY", context) + 1,
            missing_quality=self.MISSING_QUALITY_VALUES[self.parameterAsEnum(parameters, "MISSING_QUALITY", context)],
            use_diagonal=self.parameterAsEnum(parameters, "RADIUS", context) == 0,
            tolerance=self.parameterAsDouble(parameters, "TOLERANCE", context),
            surveys_in_instab=self.parameterAsBoolean(parameters, "SURVEYS_IN_INSTAB", context),
            reference_type=self.parameterAsString(parameters, "REFERENCE_TYPE", context).strip().upper()
            or TOTAL_REFERENCE,
        )
        output = PlanningOutputOptions(
            gpkg_path=Path(self.parameterAsFileOutput(parameters, "OUTPUT", context)),
            csv=self.parameterAsBoolean(parameters, "CSV", context),
            html_report=self.parameterAsBoolean(parameters, "HTML_REPORT", context),
        )

        def log(message: str, level: int):
            if level:
                feedback.reportError(message, False)
            else:
                feedback.pushInfo(message)

        db = DatabaseManager(db_path)
        if not db.connect():
            raise QgsProcessingException(self.tr("Cannot connect to the project database."))
        try:
            crs = read_crs(db)
            transform = None
            if source.sourceCrs() != crs:
                transform = QgsCoordinateTransform(source.sourceCrs(), crs, context.transformContext())
            geom = union_area((f.geometry() for f in source.getFeatures()), transform)
            area = PlanningArea(geom, source.sourceName(), source.sourceName())

            if context.project() is not None and output.gpkg_path.exists():
                remove_gpkg_layers(context.project(), output.gpkg_path)

            result = run_planning(db, area, params, output, feedback, log)
            style_and_save(result.gpkg_path, result.tables_written, result.types, result.style_field, True)
        except PlanningCanceled as e:
            raise QgsProcessingException(self.tr("Canceled")) from e
        except PlanningError as e:
            raise QgsProcessingException(str(e)) from e
        finally:
            db.disconnect()

        return {
            "OUTPUT": str(result.gpkg_path),
            "REPORT": str(result.report_path) if result.report_path else "",
            "PC1": len(result.assoc1),
            "PC1_UNCOVERED": sum(1 for a in result.assoc1 if a.total == 0),
            "PC2": len(result.assoc2),
            "PC2_UNCOVERED": sum(1 for a in result.assoc2 if a.total == 0),
        }


class CleanPolygonsAlgorithm(_MzSToolsAlgorithmBase):
    def flags(self):
        # geometry-only work: unlike the other algorithms it is thread-safe, so FlagNoThreading is dropped
        return QgsProcessingAlgorithm.flags(self)

    def name(self):
        return "clean_polygons"

    def displayName(self):
        return self.tr("Clean polygon topology")

    def group(self):
        return self.tr("Geometry")

    def groupId(self):
        return "geometry"

    def shortHelpString(self):
        return self.tr(
            "Repair the geometries of a polygon layer and remove duplicates and overlaps within the layer. "
            "Optionally a second layer (e.g. Instab with Stab) is cleaned together with the first one: "
            "overlaps between the two layers are removed too, the layer chosen as prevailing wins "
            "and the result is split back into the two layers. "
            "Within a layer (and between layers with no priority) the overlap rule decides which polygon wins: "
            "the smaller or the larger one. Small polygons are absorbed "
            "by the neighbour with the longest shared border and small gaps between polygons are filled. "
            "The input layers are not modified. A threshold of 0 disables the corresponding step; "
            "areas and tolerances are in the units of the working CRS. "
            "The optional simplification preserves the topology between polygons and requires "
            "QGIS 3.36 or later with GEOS 3.12 or later."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource("INPUT", self.tr("Polygon layer"), [SRC_POLYGON]))
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                "INPUT_2",
                self.tr("Second polygon layer, cleaned together with the first one (e.g. Instab with Stab)"),
                [SRC_POLYGON],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                "PRIORITY",
                self.tr("Prevailing layer (ignored without a second layer)"),
                options=[self.tr("First layer prevails"), self.tr("Second layer prevails")],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                "OVERLAP_RULE",
                self.tr("Overlap rule"),
                options=[self.tr("Smaller polygon prevails"), self.tr("Larger polygon prevails")],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterCrs(
                "WORK_CRS",
                self.tr("Working CRS, projected (empty = CRS of the first layer)"),
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "MIN_AREA",
                self.tr("Minimum polygon area (CRS units², 0 = disabled)"),
                type=NUM_DOUBLE,
                defaultValue=10.0,
                minValue=0.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                "DELETE_ISOLATED", self.tr("Delete small polygons without neighbours"), defaultValue=False
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "MAX_GAP_AREA",
                self.tr("Maximum area of the gaps to fill (CRS units², 0 = disabled)"),
                type=NUM_DOUBLE,
                defaultValue=10.0,
                minValue=0.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                "SIMPLIFY_TOLERANCE",
                self.tr("Topology-preserving simplification tolerance (CRS units, 0 = disabled)"),
                type=NUM_DOUBLE,
                defaultValue=0.0,
                minValue=0.0,
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink("OUTPUT", self.tr("Cleaned layer"), type=SRC_POLYGON))
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                "OUTPUT_2",
                self.tr("Cleaned second layer"),
                type=SRC_POLYGON,
                optional=True,
                createByDefault=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                "OUTPUT_MERGED",
                self.tr("Cleaned merge (LAYER_SRC field)"),
                type=SRC_POLYGON,
                optional=True,
                createByDefault=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                "OUTPUT_CHANGES",
                self.tr("Changed areas"),
                type=SRC_POLYGON,
                optional=True,
                createByDefault=False,
            )
        )

    def _sink(self, parameters, name, context, fields, crs, required=False):
        sink, dest_id = self.parameterAsSink(parameters, name, context, fields, Qgis.WkbType.MultiPolygon, crs)
        if sink is None and (required or parameters.get(name) not in (None, "")):
            raise QgsProcessingException(self.invalidSinkError(parameters, name))
        return sink, dest_id

    @staticmethod
    def _passthrough_geometry(geom):
        """The geometry of an unprocessed feature for the MultiPolygon outputs: a polygon as is, else NULL."""
        if geom.isNull() or geom.isEmpty() or geom.type() != Qgis.GeometryType.Polygon:
            return QgsGeometry()
        out = QgsGeometry(geom)
        out.convertToMultiType()
        return out

    def _read(self, source, crs, context, feedback):
        """Return the (fid, geometry in the working CRS) list and the {fid: attributes} map of a source."""
        transform = None
        if source.sourceCrs() != crs:
            transform = QgsCoordinateTransform(source.sourceCrs(), crs, context.transformContext())
        geoms = []
        attrs = {}
        for feature in source.getFeatures():
            if feedback.isCanceled():
                break
            geom = QgsGeometry(feature.geometry())
            if transform is not None and not geom.isNull():
                geom.transform(transform)
            geoms.append((feature.id(), geom))
            attrs[feature.id()] = feature.attributes()
        return geoms, attrs

    def processAlgorithm(self, parameters, context, feedback):
        sources = []
        for name in ("INPUT", "INPUT_2"):
            if name == "INPUT_2" and parameters.get(name) in (None, ""):
                break
            source = self.parameterAsSource(parameters, name, context)
            if source is None:
                raise QgsProcessingException(self.invalidSourceError(parameters, name))
            sources.append(source)
        two_layers = len(sources) == 2
        if two_layers and parameters.get("OUTPUT_2") in (None, ""):
            raise QgsProcessingException(
                self.tr("The output for the second layer is required when a second layer is given.")
            )

        # engine keys: the source names, made unique
        keys = [sources[0].sourceName() or "1"]
        if two_layers:
            key_2 = sources[1].sourceName() or "2"
            keys.append(f"{key_2} (2)" if key_2 == keys[0] else key_2)

        if parameters.get("WORK_CRS") in (None, ""):
            crs = sources[0].sourceCrs()
        else:
            crs = self.parameterAsCrs(parameters, "WORK_CRS", context)
        if not crs.isValid() or crs.isGeographic():
            raise QgsProcessingException(self.tr("A projected CRS is required to compute areas: set the working CRS."))

        priority_layer = None
        if two_layers:
            priority_layer = keys[self.parameterAsEnum(parameters, "PRIORITY", context)]
        params = CleanerParams(
            priority_layer=priority_layer,
            smaller_prevails=self.parameterAsEnum(parameters, "OVERLAP_RULE", context) == 0,
            min_area=self.parameterAsDouble(parameters, "MIN_AREA", context),
            delete_isolated=self.parameterAsBoolean(parameters, "DELETE_ISOLATED", context),
            max_gap_area=self.parameterAsDouble(parameters, "MAX_GAP_AREA", context),
            simplify_tolerance=self.parameterAsDouble(parameters, "SIMPLIFY_TOLERANCE", context),
        )

        read = [self._read(source, crs, context, feedback) for source in sources]
        if feedback.isCanceled():
            return {}

        try:
            result = clean_polygons(
                {key: geoms for key, (geoms, _attrs) in zip(keys, read, strict=True)}, params, feedback
            )
        except CleanerError as e:
            raise QgsProcessingException(str(e)) from e
        except CleanerCanceled:
            return {}

        sink_names = ["OUTPUT", "OUTPUT_2"]
        sinks = []
        outputs = {}
        for source, name in zip(sources, sink_names, strict=False):
            sink, dest_id = self._sink(parameters, name, context, source.fields(), crs, True)
            sinks.append(sink)
            outputs[name] = dest_id

        fields_merged = QgsFields(sources[0].fields())
        for source in sources[1:]:
            for field in source.fields():
                if fields_merged.indexFromName(field.name()) == -1:
                    fields_merged.append(QgsField(field))
        fields_merged.append(QgsField("LAYER_SRC", QVariantCompat.String))
        sink_merged, id_merged = self._sink(parameters, "OUTPUT_MERGED", context, fields_merged, crs)

        fields_changes = QgsFields()
        fields_changes.append(QgsField("layer", QVariantCompat.String))
        fields_changes.append(QgsField("fid", QVariantCompat.Int))
        fields_changes.append(QgsField("change", QVariantCompat.String))
        fields_changes.append(QgsField("area", QVariantCompat.Double))
        sink_changes, id_changes = self._sink(parameters, "OUTPUT_CHANGES", context, fields_changes, crs)

        # features that cannot be processed (NULL, empty or non-polygonal geometry) are copied unchanged
        skipped = set(result.stats.skipped)
        for key, source, (geoms, attrs), sink in zip(keys, sources, read, sinks, strict=True):
            for fid, original in geoms:
                geom = result.geometries.get((key, fid))
                if geom is None and (key, fid) in skipped:
                    geom = self._passthrough_geometry(original)
                if geom is None:
                    continue
                feature = QgsFeature(source.fields())
                feature.setAttributes(attrs[fid])
                feature.setGeometry(geom)
                sink.addFeature(feature)
                if sink_merged is not None:
                    merged = QgsFeature(fields_merged)
                    for field, value in zip(source.fields(), attrs[fid], strict=True):
                        merged.setAttribute(field.name(), value)
                    merged.setAttribute("LAYER_SRC", key)
                    merged.setGeometry(geom)
                    sink_merged.addFeature(merged)

        feedback.pushInfo(format_summary(result.stats))
        for key, (geoms, _attrs) in zip(keys, read, strict=True):
            originals = {fid: geom for fid, geom in geoms}
            updates, deletes = build_edits(originals, result, key)
            feedback.pushInfo(
                self.tr("{0}: {1} features modified, {2} deleted").format(key, len(updates), len(deletes))
            )
            if sink_changes is not None:
                for fid, change, geom in change_areas(originals, updates, deletes):
                    feature = QgsFeature(fields_changes)
                    feature.setAttributes([key, fid, change, geom.area()])
                    feature.setGeometry(geom)
                    sink_changes.addFeature(feature)
        for key, fid in result.stats.skipped:
            feedback.pushWarning(
                self.tr(
                    "{0} feature {1}: empty or non-polygonal geometry, not processed "
                    "(attributes kept, non-polygonal geometry set to NULL)"
                ).format(key, fid)
            )
        if skipped:
            feedback.pushWarning(
                self.tr("{0} features with NULL, empty or non-polygonal geometry were not processed.").format(
                    len(skipped)
                )
            )

        if sink_merged is not None:
            outputs["OUTPUT_MERGED"] = id_merged
        if sink_changes is not None:
            outputs["OUTPUT_CHANGES"] = id_changes
        return outputs
