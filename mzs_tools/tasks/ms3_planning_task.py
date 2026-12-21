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

from qgis.core import QgsFeedback, QgsTask
from qgis.PyQt.QtCore import pyqtSignal

from ..core.db_manager import DatabaseManager
from ..core.ms3_planning.model import (
    PlanningArea,
    PlanningCanceled,
    PlanningOutputOptions,
    PlanningParams,
    PlanningResult,
)
from ..core.ms3_planning.planning import run_planning


class MS3PlanningTask(QgsTask):
    """Background MS3 survey planning: reads the project database and writes the results GeoPackage and the report."""

    # (message, level) emitted from run(): queued to the dialog, level 0 = info, 1 = warning
    message = pyqtSignal(str, int)

    def __init__(
        self,
        db_path: Path,
        area: PlanningArea,
        params: PlanningParams,
        output: PlanningOutputOptions,
    ):
        super().__init__("MzS Tools - MS3 survey planning", QgsTask.Flag.CanCancel)
        self.db_path = db_path
        self.area = area
        self.params = params
        self.output = output
        self.feedback = QgsFeedback()
        self.feedback.progressChanged.connect(self.setProgress)
        self.result: PlanningResult | None = None
        self.exception: Exception | None = None

    def run(self) -> bool:
        self.result = None
        self.exception = None
        # a spatialite connection is bound to the thread that creates it: the project connection cannot be used here
        db = DatabaseManager(self.db_path)
        try:
            db.connect()
            self.result = run_planning(
                db,
                self.area,
                self.params,
                self.output,
                self.feedback,
                lambda msg, level: self.message.emit(msg, level),
            )
        except PlanningCanceled:
            return False
        except Exception as e:
            self.exception = e
            return False
        finally:
            db.disconnect()
        return True

    def cancel(self):
        self.feedback.cancel()
        super().cancel()
