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

from qgis.core import QgsFeedback, QgsGeometry, QgsTask

from ..core.polygon_cleaner import CleanerCanceled, CleanerParams, CleanerResult, clean_polygons


class CleanPolygonsTask(QgsTask):
    """Background topological cleanup of the geometries of one or more polygon layers."""

    def __init__(
        self,
        layers: dict[str, list[tuple[int, QgsGeometry]]],
        params: CleanerParams,
    ):
        super().__init__("MzS Tools - polygon topology cleanup", QgsTask.Flag.CanCancel)
        self.layers = layers
        self.params = params
        self.feedback = QgsFeedback()
        self.feedback.progressChanged.connect(self.setProgress)
        self.result: CleanerResult | None = None
        self.exception: Exception | None = None

    def run(self) -> bool:
        self.result = None
        self.exception = None
        try:
            self.result = clean_polygons(self.layers, self.params, self.feedback)
        except CleanerCanceled:
            return False
        except Exception as e:
            self.exception = e
            return False
        return True

    def cancel(self):
        self.feedback.cancel()
        super().cancel()
