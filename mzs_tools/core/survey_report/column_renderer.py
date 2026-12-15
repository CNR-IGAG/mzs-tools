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

"""Qt drawing of the stratigraphic columns: vector PDF, PNG file or QImage (preview)."""

from pathlib import Path

from qgis.PyQt.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from qgis.PyQt.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QPixmap,
    QTransform,
)

from .lithology import PATTERN_TILES, ZONE_COLORS, lithology_color, pattern_id, pattern_path
from .model import ColumnItem, ColumnLabel, ReportData, column_file_stem, columns_to_draw, format_value, ticks
from .texts import depth_axis_label

# geometry of the drawing, in drawing units (same as the SVG column of the HTML report)
WIDTH, HEIGHT = 200, 408
LEFT, TOP, BOTTOM = 52, 52, 16  # x of the column, y of the column top, bottom margin
COLUMN_WIDTH = 100
SCALE = 1.6  # 1 drawing unit = 1.6 points
HATCH_ZONE_COLOR = "FF4019"  # fallback colour of the hatch of the 2099 label box

_TEXT_COLOR = "#222222"
_AXIS_COLOR = "#555555"
_SUBTITLE_COLOR = "#8c949c"

_brush_cache: dict[str, QBrush] = {}


def _pattern_brush(pid: str) -> QBrush:
    """Tiled brush of a hatch pattern, scaled to the size of its tile in drawing units."""
    brush = _brush_cache.get(pid)
    if brush is None:
        pixmap = QPixmap(str(pattern_path(pid)))
        brush = QBrush(pixmap)
        if pixmap.width() and pixmap.height():
            w, h = PATTERN_TILES[pid]
            brush.setTransform(QTransform().scale(w / pixmap.width(), h / pixmap.height()))
        _brush_cache[pid] = brush
    return brush


def _wave_coords(x0: float, x1: float, yb: float, amp: float = 6.5):
    """Wavy base of the column: (y on the right, [(c1x, c1y, c2x, c2y, x, y) x 2] from x1 to x0)."""
    w = (x1 - x0) / 2.0
    xm = x1 - w
    y_right, y_mid, y_left = yb - amp * 0.4, yb + amp * 0.6, yb - amp * 0.2
    return y_right, [
        (x1 - w * 0.4, y_right + amp * 2.2, xm + w * 0.5, yb - amp * 1.4, xm, y_mid),
        (xm - w * 0.5, yb + amp * 2.0, x0 + w * 0.4, yb - amp * 1.6, x0, y_left),
    ]


def _font(px: int, bold: bool = False) -> QFont:
    font = QFont("Helvetica")
    font.setPixelSize(px)
    font.setBold(bold)
    return font


def _text_width(text: str, font: QFont) -> float:
    return QFontMetricsF(font).horizontalAdvance(text)


def _draw_text(p: QPainter, x: float, y: float, text: str, px: int, color: str, bold: bool = False, anchor: str = "s"):
    """Text with baseline at y; anchor "s" = start, "c" = centre, "e" = end at x."""
    font = _font(px, bold)
    p.setFont(font)
    p.setPen(QPen(QColor(color)))
    width = _text_width(text, font)
    xx = x - width / 2.0 if anchor == "c" else (x - width if anchor == "e" else x)
    p.drawText(QPointF(xx, y), text)


def _draw_hatched_box(p: QPainter, rect: QRectF, line_color: QColor):
    """Label box of a hatched zone (2099): white background, cross hatch of the zone colour, border."""
    p.setBrush(QBrush(QColor("#ffffff")))
    p.drawRect(rect)
    p.save()
    p.setClipRect(rect)
    p.setPen(QPen(QColor("#" + ZONE_COLORS.get("2099", HATCH_ZONE_COLOR)), 1.7))
    k = 0.7
    step = 22 * k
    y = rect.top() - step
    while y < rect.bottom() + step:
        x = rect.left() - step
        while x < rect.right() + step:
            p.drawLine(QPointF(x, y), QPointF(x + 10 * k, y + 10 * k))
            p.drawLine(QPointF(x + 11.5 * k, y + 21 * k), QPointF(x + 21.5 * k, y + 11 * k))
            x += step
        y += step
    p.restore()
    p.setBrush(QBrush(Qt.BrushStyle.NoBrush))
    p.setPen(QPen(line_color, 1))
    p.drawRect(rect)


def _draw_title(p: QPainter, label: ColumnLabel | str, xc: float):
    if isinstance(label, ColumnLabel):
        zone = str(label.zone)
        x0 = xc - (_text_width(zone, _font(12, True)) + 40) / 2.0
        rect = QRectF(x0, 3, 32, 24)
        black = QColor(_TEXT_COLOR)
        p.setPen(QPen(black, 1))
        if label.hatched:
            _draw_hatched_box(p, rect, black)
        else:
            p.setBrush(QBrush(QColor("#" + label.color)))
            p.drawRect(rect)
        _draw_text(p, x0 + 40, 20, zone, 12, _TEXT_COLOR, True)
        _draw_text(p, xc, 40, f"({label.survey_id})", 9, _SUBTITLE_COLOR, False, "c")
    else:
        for k, line in enumerate(str(label).split("\n")):
            _draw_text(p, xc, 13 + 12 * k, line, 12, _TEXT_COLOR, True, "c")


def render_column(item: ColumnItem, axis_max: float | None, target: Path | None, fmt: str = "pdf") -> QImage | None:
    """Draw a stratigraphic column, depth downwards, like the SVG chart of the HTML report.

    fmt "pdf" (vector) or "png" (2x image) writes `target`; fmt "image" returns a 1x QImage (preview).
    """
    plot_h = HEIGHT - TOP - BOTTOM
    amax = axis_max or item.depth
    sc = plot_h / amax if amax else 1.0
    img = None
    if fmt == "pdf":
        writer = QPdfWriter(str(target))
        writer.setResolution(72)
        writer.setPageSize(
            QPageSize(QSizeF(WIDTH * SCALE * 25.4 / 72, HEIGHT * SCALE * 25.4 / 72), QPageSize.Unit.Millimeter)
        )
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
        writer.setTitle(f"Stratigraphic column {item.survey_id}")
        p = QPainter(writer)
    else:
        factor = 2.0 if fmt == "png" else 1.0
        img = QImage(int(WIDTH * SCALE * factor), int(HEIGHT * SCALE * factor), QImage.Format.Format_ARGB32)
        img.fill(QColor("#ffffff"))
        p = QPainter(img)
        p.scale(factor, factor)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.scale(SCALE, SCALE)

        _draw_title(p, item.label, LEFT + COLUMN_WIDTH / 2)

        # grid and depth axis
        for t in ticks(0, amax):
            y = TOP + t * sc
            p.setPen(QPen(QColor("#d5d9de"), 0.8))
            p.drawLine(QPointF(LEFT - 4, y), QPointF(LEFT + COLUMN_WIDTH, y))
            _draw_text(p, LEFT - 7, y + 3, format_value(t), 10, _AXIS_COLOR, False, "e")
        p.save()
        p.translate(10, TOP + plot_h / 2.0)
        p.rotate(-90)
        _draw_text(p, 0, 0, depth_axis_label(), 10, _AXIS_COLOR, False, "c")
        p.restore()

        # outline with wavy base
        y_base = TOP + sum(s.thickness for s in item.segments) * sc
        y_right, curves = _wave_coords(LEFT, LEFT + COLUMN_WIDTH, y_base)
        outline = QPainterPath()
        outline.moveTo(LEFT, TOP)
        outline.lineTo(LEFT + COLUMN_WIDTH, TOP)
        outline.lineTo(LEFT + COLUMN_WIDTH, y_right)
        for c in curves:
            outline.cubicTo(QPointF(c[0], c[1]), QPointF(c[2], c[3]), QPointF(c[4], c[5]))
        outline.closeSubpath()

        # strata, clipped to the outline
        p.save()
        p.setClipPath(outline)
        p.setPen(QPen(Qt.PenStyle.NoPen))
        y = TOP
        last = len(item.segments) - 1
        for i, seg in enumerate(item.segments):
            h = seg.thickness * sc
            if not seg.gap:
                # colour and hatch of the last stratum fill up to the wavy base
                rect = QRectF(LEFT, y, COLUMN_WIDTH, h + (BOTTOM if i == last else 0))
                p.setBrush(QBrush(QColor("#" + lithology_color(seg.code))))
                p.drawRect(rect)
                pid = pattern_id(seg.code) or ""
                hatched = pid in PATTERN_TILES  # SOLID has no tile
                if hatched:
                    p.setBrush(_pattern_brush(pid))
                    p.setBrushOrigin(QPointF(0, 0))
                    p.drawRect(rect)
                if h >= 11:
                    if hatched:  # label on a light box, readable over the hatch
                        w = max(len(seg.label) * 5.0 + 8, _text_width(seg.label, _font(9)) + 8)
                        p.setBrush(QBrush(QColor(255, 255, 255, 204)))
                        p.drawRoundedRect(QRectF(LEFT + COLUMN_WIDTH / 2 - w / 2, y + h / 2 - 5.5, w, 11), 2, 2)
                    _draw_text(p, LEFT + COLUMN_WIDTH / 2, y + h / 2 + 3, seg.label, 9, _TEXT_COLOR, False, "c")
            y += h
        p.restore()

        p.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        pen = QPen(QColor("#2b2f36"), 1.2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawPath(outline)
        p.setPen(QPen(QColor("#777777"), 1))
        p.drawLine(QPointF(LEFT, TOP), QPointF(LEFT, TOP + plot_h))
    finally:
        p.end()
    if img is None:  # pdf
        return None
    if fmt == "png":
        img.save(str(target), "PNG")
        return None
    return img


def export_columns(report: ReportData, folder: Path, common_scale: bool = False) -> tuple[int, list[tuple[str, str]]]:
    """One PDF and one PNG per stratigraphic column (one per Tipo_z) in `folder`.

    Returns the number of columns written (each = a .pdf + a .png) and the skipped (survey id, zone) pairs.
    """
    columns, skipped = columns_to_draw(report, common_scale)
    if columns:
        folder.mkdir(parents=True, exist_ok=True)
        for zone, item, axis_max in columns:
            stem = folder / column_file_stem(zone)
            render_column(item, axis_max, stem.with_suffix(".pdf"), "pdf")
            render_column(item, axis_max, stem.with_suffix(".png"), "png")
    return len(columns), skipped
