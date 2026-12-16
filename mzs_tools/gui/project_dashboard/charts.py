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

"""QPainter chart widgets for the project dashboard.

The widgets know nothing about the statistics model: they only draw the plain
rows/slices they are given, in the current palette on screen and in a fixed light
theme when exported to SVG (for the HTML report).
"""

import math
from dataclasses import dataclass

from qgis.PyQt.QtCore import QBuffer, QCoreApplication, QIODevice, QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from qgis.PyQt.QtSvg import QSvgGenerator
from qgis.PyQt.QtWidgets import QSizePolicy, QWidget

SERIES_COLORS = (
    "#4e79a7",
    "#f28e2b",
    "#e15759",
    "#76b7b2",
    "#59a14f",
    "#edc948",
    "#b07aa1",
    "#ff9da7",
    "#9c755f",
    "#bab0ac",
)
STATUS_COLORS = {
    "error": "#d7191c",
    "warning": "#f39c12",
    "info": "#2c7bb6",
    "pass": "#1a9641",  # check status, not a password # nosec B105
    "not_run": "#9e9e9e",
}

ROW_HEIGHT = 22
COLUMN_CHART_HEIGHT = 190
RING_SIZE = 130

_ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_ALIGN_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_ALIGN_CENTER = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
_ALIGN_TOP_CENTER = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop


@dataclass(frozen=True)
class ChartTheme:
    """Colours used to draw chart text, secondary text and grid/track lines."""

    text: QColor
    muted: QColor
    grid: QColor

    @classmethod
    def from_palette(cls, palette: QPalette) -> "ChartTheme":
        return cls(
            text=QColor(palette.color(QPalette.ColorRole.WindowText)),
            muted=QColor(palette.color(QPalette.ColorRole.PlaceholderText)),
            grid=QColor(palette.color(QPalette.ColorRole.Mid)),
        )

    @classmethod
    def light(cls) -> "ChartTheme":
        return cls(text=QColor("#202020"), muted=QColor("#6b6b6b"), grid=QColor("#dddddd"))


@dataclass(frozen=True)
class BarRow:
    label: str
    value: float
    text: str
    color: str | None = None


@dataclass(frozen=True)
class Slice:
    label: str
    value: float
    color: str
    text: str


def _format_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.1f}"


def _scaled_font(font: QFont, delta: float, bold: bool = False) -> QFont:
    scaled = QFont(font)
    size = font.pointSizeF()
    if size > 0:
        scaled.setPointSizeF(max(1.0, size + delta))
    scaled.setBold(bold)
    return scaled


class ChartWidget(QWidget):
    """Base class: handles the empty state, geometry and SVG export."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._empty_text = QCoreApplication.translate("DashboardCharts", "No data")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def set_empty_text(self, text: str) -> None:
        self._empty_text = text
        self.update()

    def has_data(self) -> bool:
        raise NotImplementedError

    def preferred_height(self) -> int:
        raise NotImplementedError

    def paint_chart(self, painter: QPainter, rect: QRectF, theme: ChartTheme) -> None:
        raise NotImplementedError

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint(painter, QRectF(self.rect()), ChartTheme.from_palette(self.palette()))
        finally:
            painter.end()

    def _paint(self, painter: QPainter, rect: QRectF, theme: ChartTheme) -> None:
        if not self.has_data():
            painter.setPen(theme.muted)
            painter.drawText(rect, _ALIGN_CENTER, self._empty_text)
            return
        self.paint_chart(painter, rect, theme)

    def _update_geometry(self) -> None:
        self.setMinimumHeight(self.preferred_height())
        self.update()

    def to_svg(self, width: int = 640) -> bytes:
        """Render the chart as SVG with the light theme, `width` px wide."""
        height = self.preferred_height()
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        generator = QSvgGenerator()
        generator.setOutputDevice(buffer)
        generator.setSize(QSize(width, height))
        generator.setViewBox(QRectF(0, 0, width, height))
        painter = QPainter(generator)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint(painter, QRectF(0, 0, width, height), ChartTheme.light())
        finally:
            painter.end()
        buffer.close()
        return bytes(buffer.data())


class BarChart(ChartWidget):
    """Horizontal bars with a label column on the left and a value text on the right."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._rows: list[BarRow] = []
        self._max_value: float | None = None
        self._update_geometry()

    def set_data(self, rows: list[BarRow], max_value: float | None = None) -> None:
        self._rows = list(rows)
        self._max_value = max_value
        self._update_geometry()

    def has_data(self) -> bool:
        return bool(self._rows)

    def preferred_height(self) -> int:
        return max(40, 8 + len(self._rows) * ROW_HEIGHT)

    def paint_chart(self, painter: QPainter, rect: QRectF, theme: ChartTheme) -> None:
        metrics = painter.fontMetrics()
        label_width = min(220.0, 0.4 * rect.width())
        gap = 8.0
        text_width = max((metrics.horizontalAdvance(row.text) for row in self._rows), default=0)
        bar_left = rect.left() + label_width + gap
        bar_span = max(0.0, rect.right() - bar_left - text_width - gap)
        scale_max = self._max_value or max((row.value for row in self._rows), default=0.0)
        bar_height = min(14.0, ROW_HEIGHT - 6.0)

        painter.setPen(Qt.PenStyle.NoPen)
        for index, row in enumerate(self._rows):
            top = rect.top() + 4 + index * ROW_HEIGHT
            row_rect = QRectF(rect.left(), top, label_width, ROW_HEIGHT)
            painter.setPen(theme.text)
            painter.drawText(
                row_rect,
                _ALIGN_LEFT,
                metrics.elidedText(row.label, Qt.TextElideMode.ElideRight, int(label_width)),
            )

            fraction = min(1.0, row.value / scale_max) if scale_max > 0 else 0.0
            width = bar_span * fraction
            if row.value > 0:
                width = max(width, 2.0)
            color = QColor(row.color or SERIES_COLORS[index % len(SERIES_COLORS)])
            bar_rect = QRectF(bar_left, top + (ROW_HEIGHT - bar_height) / 2, width, bar_height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(bar_rect, 2, 2)

            painter.setPen(theme.text)
            painter.drawText(
                QRectF(bar_left + width + 6, top, max(text_width + gap, 1.0), ROW_HEIGHT),
                _ALIGN_LEFT,
                row.text,
            )


class ColumnChart(ChartWidget):
    """Vertical columns with y gridlines and thinned-out x labels."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._rows: list[tuple[str, float]] = []
        self._color = SERIES_COLORS[0]
        self._update_geometry()

    def set_data(self, rows: list[tuple[str, float]], color: str) -> None:
        self._rows = list(rows)
        self._color = color
        self._update_geometry()

    def has_data(self) -> bool:
        return any(value > 0 for _, value in self._rows)

    def preferred_height(self) -> int:
        return COLUMN_CHART_HEIGHT

    def paint_chart(self, painter: QPainter, rect: QRectF, theme: ChartTheme) -> None:
        font = painter.font()
        small = _scaled_font(font, -1)
        painter.setFont(small)
        metrics = painter.fontMetrics()

        steps = 4
        maximum = max(value for _, value in self._rows)
        if all(float(value).is_integer() for _, value in self._rows):
            # integer data: round the axis up so the 4 gridlines carry whole numbers
            maximum = math.ceil(maximum / steps) * steps
        step_labels = [_format_number(maximum * i / steps) for i in range(steps + 1)]
        left = rect.left() + max(metrics.horizontalAdvance(label) for label in step_labels) + 10
        right = rect.right() - 8
        top = rect.top() + metrics.height() + 6
        bottom = rect.bottom() - metrics.height() - 8
        plot_width = max(1.0, right - left)
        plot_height = max(1.0, bottom - top)

        # gridlines and y labels
        for i, label in enumerate(step_labels):
            y = bottom - plot_height * i / steps
            painter.setPen(QPen(theme.grid, 1))
            painter.drawLine(QPointF(left, y), QPointF(right, y))
            painter.setPen(theme.muted)
            painter.drawText(
                QRectF(rect.left(), y - metrics.height() / 2, left - rect.left() - 6, metrics.height()),
                _ALIGN_RIGHT,
                label,
            )

        count = len(self._rows)
        column_width = plot_width / count
        bar_width = min(40.0, column_width * 0.7)
        every = max(1, math.ceil(count * 40 / plot_width))
        color = QColor(self._color)
        for index, (label, value) in enumerate(self._rows):
            center = left + column_width * (index + 0.5)
            height = plot_height * value / maximum if maximum > 0 else 0.0
            if value > 0:
                height = max(height, 1.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(QRectF(center - bar_width / 2, bottom - height, bar_width, height), 2, 2)
                if column_width >= 18:
                    painter.setPen(theme.text)
                    painter.drawText(
                        QRectF(
                            center - column_width / 2,
                            bottom - height - metrics.height() - 2,
                            column_width,
                            metrics.height(),
                        ),
                        _ALIGN_CENTER,
                        _format_number(value),
                    )
            if index % every == 0:
                label_width = column_width * every
                painter.setPen(theme.muted)
                painter.drawText(
                    QRectF(center - label_width / 2, bottom + 4, label_width, metrics.height()),
                    _ALIGN_TOP_CENTER,
                    metrics.elidedText(label, Qt.TextElideMode.ElideRight, int(label_width)),
                )
        painter.setFont(font)


class DonutChart(ChartWidget):
    """Ring made of coloured arcs with a centre text and a legend on the right."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._slices: list[Slice] = []
        self._center_text = ""
        self._center_caption = ""
        self._update_geometry()

    def set_data(self, slices: list[Slice], center_text: str, center_caption: str) -> None:
        self._slices = list(slices)
        self._center_text = center_text
        self._center_caption = center_caption
        self._update_geometry()

    def has_data(self) -> bool:
        return sum(item.value for item in self._slices if item.value > 0) > 0

    def preferred_height(self) -> int:
        return max(180, 20 * len(self._slices) + 20)

    def paint_chart(self, painter: QPainter, rect: QRectF, theme: ChartTheme) -> None:
        font = painter.font()
        metrics = painter.fontMetrics()
        diameter = max(20.0, min(rect.height() - 16, 0.45 * rect.width()))
        thickness = diameter * 0.28
        ring_left = rect.left() + 8
        ring_top = rect.top() + (rect.height() - diameter) / 2
        arc_rect = QRectF(ring_left, ring_top, diameter, diameter).adjusted(
            thickness / 2, thickness / 2, -thickness / 2, -thickness / 2
        )

        total = sum(item.value for item in self._slices if item.value > 0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cumulative = 0.0
        full_circle = 360 * 16
        for item in self._slices:
            if item.value <= 0:
                continue
            start = round(cumulative / total * full_circle)
            cumulative += item.value
            end = round(cumulative / total * full_circle)
            pen = QPen(QColor(item.color), thickness)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawArc(arc_rect, 90 * 16 - start, -(end - start))

        # centre text
        inner = diameter - 2 * thickness - 6
        center_x = ring_left + diameter / 2
        center_y = ring_top + diameter / 2
        big = _scaled_font(font, 4, bold=True)
        painter.setFont(big)
        big_metrics = painter.fontMetrics()
        has_caption = bool(self._center_caption)
        block = big_metrics.height() + (metrics.height() if has_caption else 0)
        top = center_y - block / 2
        painter.setPen(theme.text)
        painter.drawText(
            QRectF(center_x - inner / 2, top, inner, big_metrics.height()),
            _ALIGN_CENTER,
            big_metrics.elidedText(self._center_text, Qt.TextElideMode.ElideRight, int(inner)),
        )
        painter.setFont(font)
        if has_caption:
            painter.setPen(theme.muted)
            painter.drawText(
                QRectF(center_x - inner / 2, top + big_metrics.height(), inner, metrics.height()),
                _ALIGN_CENTER,
                metrics.elidedText(self._center_caption, Qt.TextElideMode.ElideRight, int(inner)),
            )

        # legend
        legend_left = ring_left + diameter + 24
        legend_right = rect.right() - 8
        legend_top = rect.top() + (rect.height() - 20 * len(self._slices)) / 2
        for index, item in enumerate(self._slices):
            y = legend_top + index * 20
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(item.color))
            painter.drawRoundedRect(QRectF(legend_left, y + 5, 10, 10), 2, 2)
            text_width = metrics.horizontalAdvance(item.text)
            text_rect = QRectF(legend_right - text_width, y, text_width, 20)
            label_width = max(0.0, text_rect.left() - (legend_left + 16) - 8)
            painter.setPen(theme.text)
            painter.drawText(
                QRectF(legend_left + 16, y, label_width, 20),
                _ALIGN_LEFT,
                metrics.elidedText(item.label, Qt.TextElideMode.ElideRight, int(label_width)),
            )
            painter.setPen(theme.muted)
            painter.drawText(text_rect, _ALIGN_RIGHT, item.text)


class ProgressRing(ChartWidget):
    """270° gauge with the percentage in the centre and a caption below it."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._percent: int | None = None
        self._caption = ""
        self.setFixedWidth(RING_SIZE)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._update_geometry()

    def set_value(self, percent: int | None, caption: str) -> None:
        self._percent = percent
        self._caption = caption
        self._update_geometry()

    def has_data(self) -> bool:
        return True

    def preferred_height(self) -> int:
        return RING_SIZE

    @staticmethod
    def _color_for(percent: int) -> str:
        if percent >= 90:
            return STATUS_COLORS["pass"]
        if percent >= 60:
            return STATUS_COLORS["warning"]
        return STATUS_COLORS["error"]

    def paint_chart(self, painter: QPainter, rect: QRectF, theme: ChartTheme) -> None:
        font = painter.font()
        side = min(rect.width(), rect.height())
        thickness = max(6.0, side * 0.09)
        ring = QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side).adjusted(
            thickness / 2 + 2, thickness / 2 + 2, -thickness / 2 - 2, -thickness / 2 - 2
        )

        start = 225 * 16
        span = -270 * 16
        track = QPen(theme.grid, thickness)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(track)
        painter.drawArc(ring, start, span)

        if self._percent is not None:
            clamped = max(0, min(100, self._percent))
            if clamped > 0:
                value_pen = QPen(QColor(self._color_for(clamped)), thickness)
                value_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(value_pen)
                painter.drawArc(ring, start, round(span * clamped / 100))

        inner = ring.width() - thickness * 2
        big = _scaled_font(font, 5, bold=True)
        painter.setFont(big)
        big_metrics = painter.fontMetrics()
        small = _scaled_font(font, -1)
        small_metrics_height = QFontMetrics(small).height()
        has_caption = bool(self._caption)
        block = big_metrics.height() + (small_metrics_height if has_caption else 0)
        top = ring.center().y() - block / 2
        painter.setPen(theme.text)
        text = "–" if self._percent is None else f"{self._percent}%"
        painter.drawText(QRectF(ring.center().x() - inner / 2, top, inner, big_metrics.height()), _ALIGN_CENTER, text)
        if has_caption:
            painter.setFont(small)
            painter.setPen(theme.muted)
            painter.drawText(
                QRectF(ring.center().x() - inner / 2, top + big_metrics.height(), inner, small_metrics_height),
                _ALIGN_CENTER,
                painter.fontMetrics().elidedText(self._caption, Qt.TextElideMode.ElideRight, int(inner)),
            )
        painter.setFont(font)


class KpiTile(QWidget):
    """Rounded tile with an accent strip, a bold value and a muted caption."""

    def __init__(self, caption: str, accent: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._caption = caption
        self._accent = QColor(accent)
        self._value = ""
        self.setFixedHeight(64)
        self.setMinimumWidth(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, text: str) -> None:
        self._value = text
        self.update()

    def value(self) -> str:
        return self._value

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            palette = self.palette()
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            shape = QPainterPath()
            shape.addRoundedRect(rect, 6, 6)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.color(QPalette.ColorRole.Base))
            painter.drawPath(shape)

            painter.save()
            painter.setClipPath(shape)
            painter.fillRect(QRectF(rect.left(), rect.top(), 4, rect.height()), self._accent)
            painter.restore()

            painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)

            font = painter.font()
            value_font = QFont(font)
            value_font.setPointSize(16)
            value_font.setBold(True)
            text_left = rect.left() + 14
            text_width = max(0.0, rect.right() - 6 - text_left)

            painter.setFont(value_font)
            value_metrics = painter.fontMetrics()
            painter.setFont(font)
            caption_metrics = painter.fontMetrics()
            block = value_metrics.height() + caption_metrics.height()
            top = rect.top() + (rect.height() - block) / 2

            painter.setFont(value_font)
            painter.setPen(palette.color(QPalette.ColorRole.WindowText))
            painter.drawText(
                QRectF(text_left, top, text_width, value_metrics.height()),
                _ALIGN_LEFT,
                value_metrics.elidedText(self._value, Qt.TextElideMode.ElideRight, int(text_width)),
            )
            painter.setFont(font)
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(
                QRectF(text_left, top + value_metrics.height(), text_width, caption_metrics.height()),
                _ALIGN_LEFT,
                caption_metrics.elidedText(self._caption, Qt.TextElideMode.ElideRight, int(text_width)),
            )
        finally:
            painter.end()


def status_icon(color: str, size: int = 14) -> QIcon:
    """Filled circle of `color` on a transparent pixmap."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    finally:
        painter.end()
    return QIcon(pixmap)
