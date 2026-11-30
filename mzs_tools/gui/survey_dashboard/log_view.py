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

"""Graphical survey log: lithology column, water table and a numeric depth profile."""

from pathlib import Path

from qgis.PyQt.QtCore import QCoreApplication, QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPolygonF
from qgis.PyQt.QtSvg import QSvgGenerator
from qgis.PyQt.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QWidget,
)

from .log_model import (
    GRAIN_SIZE_PROFILE,
    GRAIN_SIZE_TYPES,
    MARKER_PARAM_TYPES,
    LithologyStyle,
    LogIssue,
    ProfileSample,
    SurveyLogData,
    depth_range,
    group_markers,
    lithology_style,
    nice_tick_step,
)

AXIS_X0 = 10.0
AXIS_X1 = 50.0
COLUMN_X = 60.0
COLUMN_WIDTH = 120.0
TRACK_X = 200.0
TRACK_WIDTH = 160.0
MARGIN_TOP = 30.0
MARGIN_BOTTOM = 30.0
MIN_PPM = 10.0
DEFAULT_HEIGHT = 600.0
MARKER_BOX_WIDTH = 24.0
MARKER_MIN_HEIGHT = 6.0
MARKER_FILL = "#a6dba0"
GRAIN_BOX_WIDTH = 16.0
GRAIN_BAR_WIDTH = 80.0  # width of a 100 % fraction bar
GRAIN_ROW_HEIGHT = 11.0
# gravel and sand as in the CGT style; silt and clay as two browns (the CGT style does not separate them)
GRAIN_SIZE_FILLS = {"GH": "#adff69", "SA": "#ffe680", "LM": "#e0a46a", "AR": "#9c5a2c"}
TICK_FONT_POINTS = 7.5

UNKNOWN_FILL = "#dddddd"
WATER_COLOR = "#1f78b4"
HIGHLIGHT_COLOR = "#e31a1c"
PROFILE_COLOR = "#1b7837"
GRID_COLOR = "#e0e0e0"
FRAME_COLOR = "#888888"


def format_issue(issue: LogIssue) -> str:
    """Translated user text for a log issue, with its depth when set."""
    # literal context and text in every call, so that pylupdate extracts them
    messages = {
        "no_strata": QCoreApplication.translate("SurveyLog", "No lithology strata recorded"),
        "missing_depth": QCoreApplication.translate("SurveyLog", "Stratum with missing depth"),
        "inverted_depth": QCoreApplication.translate("SurveyLog", "Stratum with top deeper than bottom"),
        "unknown_lithology": QCoreApplication.translate("SurveyLog", "Unknown lithology code"),
        "top_mismatch": QCoreApplication.translate(
            "SurveyLog", "First stratum does not start at the top of the survey"
        ),
        "overlap": QCoreApplication.translate("SurveyLog", "Overlapping strata"),
        "gap": QCoreApplication.translate("SurveyLog", "Gap between strata"),
        "beyond_bottom": QCoreApplication.translate("SurveyLog", "Strata extend beyond the bottom of the survey"),
        "short_of_bottom": QCoreApplication.translate("SurveyLog", "Strata end above the bottom of the survey"),
        "missing_file": QCoreApplication.translate("SurveyLog", "Attached file not found"),
        "no_parameters": QCoreApplication.translate("SurveyLog", "No parameters recorded for this survey"),
    }
    text = messages.get(issue.kind, issue.kind)
    if issue.depth is not None:
        text += f" ({issue.depth:g} m)"
    return text


def _is_dark(color: QColor) -> bool:
    return 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue() < 128


class SurveyLogView(QGraphicsView):
    """Draws a SurveyLogData into a QGraphicsScene."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self._scene.setBackgroundBrush(QBrush(QColor("#ffffff")))
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._font = QFont(self.font())
        self._font.setPointSizeF(TICK_FONT_POINTS)
        self._data: SurveyLogData | None = None
        self._profile_type: str | None = None

    # ------------------------------------------------------------------ public API

    def set_data(self, data: SurveyLogData | None, profile_type: str | None) -> None:
        """Rebuild the scene for the given survey and numeric profile type."""
        self._data = data
        self._profile_type = profile_type
        self._render()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # the depth scale follows the available height
        if event.oldSize().height() != event.size().height():
            self._render()

    def _render(self) -> None:
        data = self._data
        self._scene.clear()
        value_range = depth_range(data) if data is not None else None
        if data is None or value_range is None:
            text = self._scene.addText(self.tr("No depth data for this survey"))
            text.setDefaultTextColor(QColor("#555555"))
            self._scene.setSceneRect(self._scene.itemsBoundingRect().adjusted(-10, -10, 10, 10))
            return

        top, bottom = value_range
        # fill the visible height (fallback when not shown yet); long surveys scroll below MIN_PPM
        viewport_height = self.viewport().height()
        available = viewport_height - MARGIN_TOP - MARGIN_BOTTOM if viewport_height > 100 else DEFAULT_HEIGHT
        ppm = max(MIN_PPM, available / (bottom - top))

        def y_of(depth: float) -> float:
            return MARGIN_TOP + (depth - top) * ppm

        self._draw_axis(top, bottom, y_of)
        self._draw_column(data, top, bottom, y_of)
        self._draw_water_table(data, y_of)
        self._draw_track(data, self._profile_type, top, bottom, y_of)
        self._scene.setSceneRect(self._scene.itemsBoundingRect().adjusted(-10, -10, 10, 10))

    def export_image(self, path: Path) -> bool:
        """Export the current scene as SVG (by extension) or as a 2x PNG."""
        rect = self._scene.sceneRect()
        if rect.isEmpty():
            return False
        width, height = rect.width(), rect.height()
        if path.suffix.lower() == ".svg":
            generator = QSvgGenerator()
            generator.setFileName(str(path))
            generator.setSize(QSize(int(width), int(height)))
            generator.setViewBox(QRectF(0, 0, width, height))
            painter = QPainter(generator)
            if not painter.isActive():
                return False
            try:
                self._scene.render(painter, QRectF(0, 0, width, height), rect)
            finally:
                painter.end()
            return True

        image = QImage(int(width * 2), int(height * 2), QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._scene.render(painter, QRectF(0, 0, image.width(), image.height()), rect)
        finally:
            painter.end()
        return image.save(str(path), "PNG")

    # ------------------------------------------------------------------ drawing helpers

    def _add_text(self, text: str, x: float, y: float, align: str = "left", color: str = "#000000"):
        item = QGraphicsSimpleTextItem(text)
        item.setFont(self._font)
        item.setBrush(QBrush(QColor(color)))
        width = item.boundingRect().width()
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        item.setPos(x, y)
        self._scene.addItem(item)
        return item

    def _draw_axis(self, top: float, bottom: float, y_of) -> None:
        axis_pen = QPen(QColor("#000000"), 1)
        self._scene.addLine(AXIS_X1, y_of(top), AXIS_X1, y_of(bottom), axis_pen)
        step = nice_tick_step(bottom - top)
        grid_pen = QPen(QColor(GRID_COLOR), 1)
        index = 0
        while True:
            depth = top + index * step
            if depth > bottom + 1e-9:
                break
            y = y_of(depth)
            self._scene.addLine(AXIS_X0 + 30, y, AXIS_X1, y, axis_pen)
            grid = self._scene.addLine(COLUMN_X, y, TRACK_X + TRACK_WIDTH, y, grid_pen)
            grid.setZValue(-1)
            label = self._add_text(f"{depth:g} m", AXIS_X0 + 28, 0, align="right")
            label.setPos(label.pos().x(), y - label.boundingRect().height() / 2)
            index += 1

    def _draw_column(self, data: SurveyLogData, top: float, bottom: float, y_of) -> None:
        self._add_text(self.tr("Lithology"), COLUMN_X + COLUMN_WIDTH / 2, 0, align="center")
        if data.strata_source:
            # lithology borrowed from another survey of the same site
            self._add_text(
                self.tr("from {}").format(data.strata_source),
                COLUMN_X + COLUMN_WIDTH / 2,
                13,
                align="center",
                color="#555555",
            )
        frame = self._scene.addRect(
            QRectF(COLUMN_X, y_of(top), COLUMN_WIDTH, y_of(bottom) - y_of(top)), QPen(QColor(FRAME_COLOR), 1)
        )
        frame.setZValue(0)

        for stratum in data.strata:
            if stratum.top is None or stratum.bot is None or stratum.top >= stratum.bot:
                continue
            style = lithology_style(stratum.code)
            fill = QColor(style.fill if style else UNKNOWN_FILL)
            code = stratum.code or "?"
            label = data.lithology_labels.get(code, "") if stratum.code else ""
            tooltip = f"{code} - {label}" if label else code
            tooltip += f"\n{stratum.top:g}–{stratum.bot:g} m"
            if data.strata_source:
                tooltip += "\n" + self.tr("From survey {}").format(data.strata_source)

            rect = QRectF(COLUMN_X, y_of(stratum.top), COLUMN_WIDTH, y_of(stratum.bot) - y_of(stratum.top))
            item = QGraphicsRectItem(rect)
            item.setBrush(QBrush(fill))
            item.setPen(QPen(QColor("#555555"), 1))
            item.setToolTip(tooltip)
            item.setZValue(1)
            self._scene.addItem(item)

            if style is not None:
                self._add_overlays(rect, style, fill, tooltip)

            if rect.height() >= 12:
                text = self._add_text(code, rect.center().x(), 0, align="center")
                text.setBrush(QBrush(QColor("#ffffff") if _is_dark(fill) else QColor("#000000")))
                text.setPos(text.pos().x(), rect.center().y() - text.boundingRect().height() / 2)
                text.setZValue(3)
                text.setToolTip(tooltip)

            if data.highlight_pkuid is not None and stratum.pkuid == data.highlight_pkuid:
                outline = QGraphicsRectItem(rect)
                outline.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                outline.setPen(QPen(QColor(HIGHLIGHT_COLOR), 3))
                outline.setToolTip(tooltip)
                outline.setZValue(5)
                self._scene.addItem(outline)

    def _add_overlays(self, rect: QRectF, style: LithologyStyle, fill: QColor, tooltip: str) -> None:
        contrast = QColor("#ffffff") if _is_dark(fill) else QColor("#000000")
        overlays: list[tuple[Qt.BrushStyle, QColor]] = []
        if style.fractured:
            overlays.append((Qt.BrushStyle.BDiagPattern, contrast))
        if style.stratified:
            overlays.append((Qt.BrushStyle.HorPattern, contrast))
        if style.cross_hatch:
            overlays.append((Qt.BrushStyle.DiagCrossPattern, QColor(style.cross_hatch)))
        for pattern, color in overlays:
            overlay = QGraphicsRectItem(rect)
            overlay.setBrush(QBrush(color, pattern))
            overlay.setPen(QPen(Qt.PenStyle.NoPen))
            overlay.setToolTip(tooltip)
            overlay.setZValue(2)
            self._scene.addItem(overlay)

    def _draw_water_table(self, data: SurveyLogData, y_of) -> None:
        pen = QPen(QColor(WATER_COLOR), 2, Qt.PenStyle.DashLine)
        for depth in data.water_depths:
            y = y_of(depth)
            tooltip = self.tr("Water table: {} m").format(f"{depth:g}")
            line = QGraphicsLineItem(COLUMN_X, y, COLUMN_X + COLUMN_WIDTH, y)
            line.setPen(pen)
            line.setToolTip(tooltip)
            line.setZValue(6)
            self._scene.addItem(line)
            triangle = QGraphicsPolygonItem(
                QPolygonF([QPointF(COLUMN_X - 5, y - 9), QPointF(COLUMN_X + 5, y - 9), QPointF(COLUMN_X, y)])
            )
            triangle.setBrush(QBrush(QColor(WATER_COLOR)))
            triangle.setPen(QPen(QColor(WATER_COLOR), 1))
            triangle.setToolTip(tooltip)
            triangle.setZValue(6)
            self._scene.addItem(triangle)

    def _draw_track(self, data: SurveyLogData, profile_type: str | None, top: float, bottom: float, y_of) -> None:
        if profile_type == GRAIN_SIZE_PROFILE:
            self._draw_grain_size(data, top, bottom, y_of)
            return
        samples: list[ProfileSample] = data.profiles.get(profile_type, []) if profile_type else []
        if not samples:
            return
        unit = data.profile_units.get(profile_type, "") if profile_type else ""
        header = f"{profile_type} [{unit}]" if unit else str(profile_type)
        self._add_text(header, TRACK_X + TRACK_WIDTH / 2, 0, align="center")
        if profile_type in MARKER_PARAM_TYPES:
            self._draw_markers(data, samples, top, bottom, y_of)
            return

        max_value = max(s.value for s in samples if s.value is not None)
        scale = max_value * 1.1 if max_value > 0 else 1.0

        def x_of(value: float) -> float:
            return TRACK_X + max(0.0, min(1.0, value / scale)) * TRACK_WIDTH

        frame = self._scene.addRect(
            QRectF(TRACK_X, y_of(top), TRACK_WIDTH, y_of(bottom) - y_of(top)), QPen(QColor(FRAME_COLOR), 1)
        )
        frame.setZValue(0)
        grid_pen = QPen(QColor(GRID_COLOR), 1)
        for index in range(1, 5):
            value = scale * index / 4
            x = x_of(value)
            grid = self._scene.addLine(x, y_of(top), x, y_of(bottom), grid_pen)
            grid.setZValue(-1)
            self._add_text(f"{value:.3g}", x, MARGIN_TOP - 16, align="center")

        profile_pen = QPen(QColor(PROFILE_COLOR), 2)
        previous: ProfileSample | None = None
        for sample in samples:
            x = x_of(sample.value or 0.0)
            y_top = y_of(sample.top)
            tooltip = f"{sample.value:g}" + (f" {unit}" if unit else "")
            tooltip += f"\n{sample.top:g}"
            if sample.bot is not None:
                tooltip += f"–{sample.bot:g}"
            tooltip += " m"

            if sample.bot is not None:
                segment = QGraphicsLineItem(x, y_top, x, y_of(sample.bot))
                segment.setPen(profile_pen)
                segment.setToolTip(tooltip)
                segment.setZValue(2)
                self._scene.addItem(segment)
                if previous is not None and previous.bot is not None and abs(sample.top - previous.bot) <= 0.005:
                    connector = QGraphicsLineItem(x_of(previous.value or 0.0), y_top, x, y_top)
                    connector.setPen(profile_pen)
                    connector.setZValue(2)
                    self._scene.addItem(connector)
                marker_y = (y_top + y_of(sample.bot)) / 2
            else:
                dot = QGraphicsEllipseItem(x - 3, y_top - 3, 6, 6)
                dot.setBrush(QBrush(QColor(PROFILE_COLOR)))
                dot.setPen(QPen(QColor(PROFILE_COLOR), 1))
                dot.setToolTip(tooltip)
                dot.setZValue(2)
                self._scene.addItem(dot)
                marker_y = y_top
            previous = sample

            if data.highlight_pkuid is not None and sample.pkuid == data.highlight_pkuid:
                marker = QGraphicsEllipseItem(x - 5, marker_y - 5, 10, 10)
                marker.setBrush(QBrush(QColor(HIGHLIGHT_COLOR)))
                marker.setPen(QPen(QColor("#ffffff"), 1))
                marker.setToolTip(tooltip)
                marker.setZValue(5)
                self._scene.addItem(marker)

    def _draw_grain_size(self, data: SurveyLogData, top: float, bottom: float, y_of) -> None:
        """Laboratory grain size: a sample box at each depth interval and, beside it, one bar per fraction (stacked
        vertically, each with its value): a fraction's bar spans the bar width at 100 %."""
        names = {"GH": self.tr("Gravel"), "SA": self.tr("Sand"), "LM": self.tr("Silt"), "AR": self.tr("Clay")}
        self._add_text(self.tr("Grain size [%]"), TRACK_X + TRACK_WIDTH / 2, 0, align="center")
        legend_x = TRACK_X
        for code in GRAIN_SIZE_TYPES:
            swatch = self._scene.addRect(QRectF(legend_x, 15, 8, 8), QPen(QColor(FRAME_COLOR), 1))
            swatch.setBrush(QBrush(QColor(GRAIN_SIZE_FILLS[code])))
            swatch.setToolTip(names[code])
            label = self._add_text(code, legend_x + 11, 12)
            label.setToolTip(names[code])
            legend_x += 40
        frame = self._scene.addRect(
            QRectF(TRACK_X, y_of(top), TRACK_WIDTH, y_of(bottom) - y_of(top)), QPen(QColor(FRAME_COLOR), 1)
        )
        frame.setZValue(0)

        box_x = TRACK_X + 8
        rows_x = box_x + GRAIN_BOX_WIDTH + 8
        bar_width = GRAIN_BAR_WIDTH
        last_block_bottom = float("-inf")
        for sample in data.grain_size:
            y_top = y_of(sample.top)
            y_bot = y_of(sample.bot) if sample.bot is not None else y_top
            height = max(MARKER_MIN_HEIGHT, y_bot - y_top)
            y_box = (y_top + y_bot - height) / 2
            depth_text = f"{sample.top:g}" + (f"–{sample.bot:g}" if sample.bot is not None else "") + " m"
            codes = [code for code in GRAIN_SIZE_TYPES if code in sample.fractions]
            tooltip = "\n".join(f"{names[code]} ({code}): {sample.fractions[code]:g} %" for code in codes)
            tooltip += f"\n{depth_text}"
            highlighted = data.highlight_pkuid is not None and data.highlight_pkuid in sample.pkuids

            box = QGraphicsRectItem(QRectF(box_x, y_box, GRAIN_BOX_WIDTH, height))
            box.setBrush(QBrush(QColor(MARKER_FILL)))
            box.setPen(QPen(QColor(HIGHLIGHT_COLOR if highlighted else PROFILE_COLOR), 3 if highlighted else 1))
            box.setToolTip(tooltip)
            box.setZValue(5 if highlighted else 2)
            self._scene.addItem(box)

            # the block (depth line + one row per fraction) is centred on the sample, pushed down when it would
            # overlap the previous one; a leader line then links it to its sample box
            block_height = GRAIN_ROW_HEIGHT * (len(codes) + 1)
            block_y = max((y_top + y_bot) / 2 - block_height / 2, last_block_bottom + 4)
            last_block_bottom = block_y + block_height
            leader = self._scene.addLine(
                box_x + GRAIN_BOX_WIDTH,
                y_box + height / 2,
                rows_x - 2,
                block_y + block_height / 2,
                QPen(QColor(FRAME_COLOR), 1),
            )
            leader.setZValue(1)

            depth_label = self._add_text(depth_text, rows_x, block_y, color="#555555")
            depth_label.setToolTip(tooltip)
            for index, code in enumerate(codes, start=1):
                row_y = block_y + index * GRAIN_ROW_HEIGHT
                value = sample.fractions[code]
                background = QGraphicsRectItem(QRectF(rows_x, row_y + 1, bar_width, GRAIN_ROW_HEIGHT - 2))
                background.setBrush(QBrush(QColor(GRID_COLOR)))
                background.setPen(QPen(Qt.PenStyle.NoPen))
                background.setToolTip(tooltip)
                background.setZValue(1)
                self._scene.addItem(background)
                bar = QGraphicsRectItem(
                    QRectF(rows_x, row_y + 1, bar_width * max(0.0, min(value, 100.0)) / 100.0, GRAIN_ROW_HEIGHT - 2)
                )
                bar.setBrush(QBrush(QColor(GRAIN_SIZE_FILLS[code])))
                bar.setPen(QPen(QColor("#555555"), 0.5))
                bar.setToolTip(tooltip)
                bar.setZValue(2)
                self._scene.addItem(bar)
                label = self._add_text(f"{code} {value:g}", rows_x + bar_width + 4, 0)
                label.setPos(label.pos().x(), row_y + GRAIN_ROW_HEIGHT / 2 - label.boundingRect().height() / 2)
                label.setToolTip(tooltip)
            if highlighted:
                outline = QGraphicsRectItem(QRectF(rows_x - 2, block_y, TRACK_X + TRACK_WIDTH - rows_x, block_height))
                outline.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                outline.setPen(QPen(QColor(HIGHLIGHT_COLOR), 2))
                outline.setZValue(5)
                self._scene.addItem(outline)

    def _draw_markers(
        self, data: SurveyLogData, samples: list[ProfileSample], top: float, bottom: float, y_of
    ) -> None:
        """Marker types (sample ids, SPT hit counts) have no value scale: boxes at their depths, labelled with valore.

        Contiguous intervals (e.g. the 3 increments of an SPT) form one box with dividers and a joined label."""
        frame = self._scene.addRect(
            QRectF(TRACK_X, y_of(top), TRACK_WIDTH, y_of(bottom) - y_of(top)), QPen(QColor(FRAME_COLOR), 1)
        )
        frame.setZValue(0)
        box_x = TRACK_X + 20
        last_text_bottom = float("-inf")
        for group in group_markers(samples):
            first, last = group[0], group[-1]
            y_top = y_of(first.top)
            y_bot = y_of(last.bot) if last.bot is not None else y_top
            # keep very short (or point) intervals visible
            height = max(MARKER_MIN_HEIGHT, y_bot - y_top)
            y_box = (y_top + y_bot - height) / 2
            depth_text = f"{first.top:g}" + (f"–{last.bot:g}" if last.bot is not None else "") + " m"
            tooltip = "\n".join(
                f"{s.label or '?'}: {s.top:g}" + (f"–{s.bot:g}" if s.bot is not None else "") + " m" for s in group
            )

            highlighted = data.highlight_pkuid is not None and any(s.pkuid == data.highlight_pkuid for s in group)
            box = QGraphicsRectItem(QRectF(box_x, y_box, MARKER_BOX_WIDTH, height))
            box.setBrush(QBrush(QColor(MARKER_FILL)))
            box.setPen(QPen(QColor(HIGHLIGHT_COLOR if highlighted else PROFILE_COLOR), 3 if highlighted else 1))
            box.setToolTip(tooltip)
            box.setZValue(5 if highlighted else 2)
            self._scene.addItem(box)
            divider_pen = QPen(QColor(PROFILE_COLOR), 1)
            for sample in group[1:]:
                y = y_of(sample.top)
                if y_box < y < y_box + height:
                    divider = self._scene.addLine(box_x, y, box_x + MARKER_BOX_WIDTH, y, divider_pen)
                    divider.setZValue(3)

            values = " / ".join(s.label or "?" for s in group)
            text = self._add_text(f"{values} ({depth_text})", box_x + MARKER_BOX_WIDTH + 6, 0)
            text_height = text.boundingRect().height()
            # push the label down when it would overlap the previous one
            text_y = max(y_box + height / 2 - text_height / 2, last_text_bottom + 1)
            text.setPos(text.pos().x(), text_y)
            text.setToolTip(tooltip)
            text.setZValue(3)
            last_text_bottom = text_y + text_height

    def tr(self, message: str) -> str:
        return QCoreApplication.translate(self.__class__.__name__, message)
