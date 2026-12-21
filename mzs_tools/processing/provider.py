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

from qgis.core import QgsApplication, QgsProcessingProvider
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon

from ..__about__ import DIR_PLUGIN_ROOT
from ..plugin_utils.misc import install_translator
from .algorithms import (
    CleanPolygonsAlgorithm,
    ExportProjectsInFolderToStandardAlgorithm,
    ExportProjectToStandardAlgorithm,
    ImportStandardProjectAlgorithm,
    ImportStandardProjectsInFolderAlgorithm,
    MS3SurveyPlanningAlgorithm,
    SurveyReportAlgorithm,
    UpdateProjectAlgorithm,
    UpdateProjectsInFolderAlgorithm,
)


class MzSToolsProvider(QgsProcessingProvider):
    def id(self):
        return "mzs_tools"

    def name(self):
        return "MzS Tools"

    def icon(self):
        return QIcon(str(DIR_PLUGIN_ROOT / "icon.png"))

    def loadAlgorithms(self):
        self.addAlgorithm(UpdateProjectAlgorithm())
        self.addAlgorithm(UpdateProjectsInFolderAlgorithm())
        self.addAlgorithm(ImportStandardProjectAlgorithm())
        self.addAlgorithm(ImportStandardProjectsInFolderAlgorithm())
        self.addAlgorithm(ExportProjectToStandardAlgorithm())
        self.addAlgorithm(ExportProjectsInFolderToStandardAlgorithm())
        self.addAlgorithm(CleanPolygonsAlgorithm())
        self.addAlgorithm(SurveyReportAlgorithm())
        self.addAlgorithm(MS3SurveyPlanningAlgorithm())


class MzSToolsProcessingPlugin:
    """Headless plugin object used by qgis_process (classFactory(None) followed by initProcessing())."""

    def __init__(self):
        self.provider = None
        self.translator = install_translator()

    def initProcessing(self):
        self.provider = MzSToolsProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        pass

    def unload(self):
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        if self.translator is not None:
            QCoreApplication.removeTranslator(self.translator)
            self.translator = None
