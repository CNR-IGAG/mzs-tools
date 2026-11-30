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

"""Map tool to capture the location of a new site: one click for a point, two clicks for a line."""

from qgis.core import Qgis, QgsPointXY, QgsWkbTypes
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapToolEmitPoint, QgsRubberBand
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QKeyEvent

try:
    _LINE_GEOMETRY = Qgis.GeometryType.Line
except AttributeError:  # QGIS < 3.30
    _LINE_GEOMETRY = QgsWkbTypes.LineGeometry


class SiteCaptureTool(QgsMapToolEmitPoint):
    """Captures n_points clicks (snapped when snapping is enabled) in the canvas CRS."""

    captured = pyqtSignal(list)  # list[QgsPointXY]
    canceled = pyqtSignal()

    def __init__(self, canvas: QgsMapCanvas, n_points: int) -> None:
        super().__init__(canvas)
        self._n_points = n_points
        self._points: list[QgsPointXY] = []
        self._rubber_band: QgsRubberBand | None = None
        if n_points == 2:
            self._rubber_band = QgsRubberBand(canvas, _LINE_GEOMETRY)
            self._rubber_band.setColor(QColor(255, 0, 0, 200))
            self._rubber_band.setWidth(2)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def activate(self) -> None:
        super().activate()
        self._reset()

    def deactivate(self) -> None:
        self._reset()
        super().deactivate()

    def canvasMoveEvent(self, e: QgsMapMouseEvent) -> None:
        if self._rubber_band is not None and len(self._points) == 1:
            self._rubber_band.movePoint(e.snapPoint())

    def canvasReleaseEvent(self, e: QgsMapMouseEvent) -> None:
        if e.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        point = QgsPointXY(e.snapPoint())
        self._points.append(point)
        if self._rubber_band is not None and len(self._points) == 1:
            # first vertex plus a floating one that follows the mouse
            self._rubber_band.addPoint(point, False)
            self._rubber_band.addPoint(point, True)
        if len(self._points) >= self._n_points:
            points = list(self._points)
            self._reset()
            self.captured.emit(points)

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() == Qt.Key.Key_Escape:
            e.accept()
            self._cancel()
            return
        super().keyPressEvent(e)

    def _cancel(self) -> None:
        self._reset()
        self.canceled.emit()

    def _reset(self) -> None:
        self._points = []
        if self._rubber_band is not None:
            self._rubber_band.reset(_LINE_GEOMETRY)
