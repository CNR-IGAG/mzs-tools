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

"""Explanatory figures of the MS3 survey planning dialog (QPainter, no external images).

Qt5/Qt6: enums are always scoped.
"""

import math

from qgis.PyQt.QtCore import QCoreApplication, QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTextOption
from qgis.PyQt.QtWidgets import QSizePolicy, QWidget

C_WHITE = QColor("#ffffff")
C_BG = C_WHITE
C_BORDER = QColor("#d0d0d0")
C_TXT = QColor("#333333")
C_MUTED = QColor("#777777")
C_PC1 = QColor("#C0392B")
C_PC2 = QColor("#2980B9")
C_PC3 = QColor("#27AE60")
C_MOPS = QColor("#f4ecd8")
C_MOPS2 = QColor("#e3efd9")
C_INST = QColor("#f5c6a5")


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


SCALE = ["#E74C3C", "#F39C12", "#F1C40F", "#27AE60", "#2980B9"]


class Figure(QWidget):
    @property
    def title(self) -> str:
        return ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(340, 440)
        self.setMaximumWidth(380)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    # ----------------------------------------------------------- helper
    def font_(self, delta: float = 0, bold=False):
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() + delta))
        f.setBold(bold)
        return f

    def text(self, p, x, y, s, delta: float = 0, bold=False, color=C_TXT, align=None, w=None):
        p.setFont(self.font_(delta, bold))
        p.setPen(color)
        if align is None:
            p.drawText(QPointF(x, y), s)
        else:
            opt = QTextOption(align | Qt.AlignmentFlag.AlignTop)
            opt.setWrapMode(QTextOption.WrapMode.WordWrap)
            p.drawText(QRectF(x, y - 14, w or 200, 160), s, opt)

    def box(self, p, r, fill, stroke=C_TXT, radius=6, width=1.2):
        p.setPen(QPen(stroke, width))
        p.setBrush(QBrush(fill))
        p.drawRoundedRect(r, radius, radius)

    def arrow(self, p, a, b, color=C_MUTED):
        p.setPen(QPen(color, 1.6))
        p.drawLine(a, b)
        ang = math.atan2(b.y() - a.y(), b.x() - a.x())
        s = 7
        pts = [
            b,
            QPointF(b.x() - s * math.cos(ang - 0.45), b.y() - s * math.sin(ang - 0.45)),
            QPointF(b.x() - s * math.cos(ang + 0.45), b.y() - s * math.sin(ang + 0.45)),
        ]
        p.setBrush(QBrush(color))
        p.drawPolygon(QPolygonF(pts))

    def dot(self, p, c, r, color, outline=C_WHITE):
        p.setPen(QPen(outline, 1))
        p.setBrush(QBrush(color))
        p.drawEllipse(c, r, r)

    def mark(self, p, c, ok):
        """Draw a green check mark or a red cross."""
        if ok:
            p.setPen(QPen(C_PC3, 2.4))
            p.drawLine(QPointF(c.x() - 5, c.y()), QPointF(c.x() - 1, c.y() + 4))
            p.drawLine(QPointF(c.x() - 1, c.y() + 4), QPointF(c.x() + 6, c.y() - 5))
        else:
            p.setPen(QPen(C_PC1, 2.4))
            p.drawLine(QPointF(c.x() - 4, c.y() - 4), QPointF(c.x() + 4, c.y() + 4))
            p.drawLine(QPointF(c.x() - 4, c.y() + 4), QPointF(c.x() + 4, c.y() - 4))

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(C_BORDER, 1))
        p.setBrush(QBrush(C_BG))
        p.drawRoundedRect(r, 8, 8)
        self.text(p, 14, 24, self.title, 0.5, True)
        p.save()
        self.draw(p, QRectF(12, 36, self.width() - 24, self.height() - 48))
        p.restore()
        p.end()

    def draw(self, p, r):
        pass


# ===========================================================================
class DataFlowFigure(Figure):
    @property
    def title(self) -> str:
        return tr("From the database to the GeoPackage")

    def draw(self, p, r):
        x0, w = r.left(), r.width()
        # input
        b1 = QRectF(x0, r.top() + 4, w * 0.56, 98)
        self.box(p, b1, QColor("#eaf2fb"), C_PC2)
        self.text(p, b1.left() + 8, b1.top() + 18, "indagini.sqlite", 0, True, C_PC2)
        for i, t in enumerate(
            ["sito_puntuale / _lineare", "indagini_* · parametri_*", "stab_l1 · instab_l1", "tbl_tipo_ind_*"]
        ):
            self.text(p, b1.left() + 8, b1.top() + 38 + i * 16, t, -1.5)
        b2 = QRectF(x0 + w * 0.60, r.top() + 4, w * 0.40, 98)
        self.box(p, b2, QColor("#fbf3e6"), QColor("#b9770e"))
        self.text(p, b2.left() + 8, b2.top() + 18, tr("MS3 area"), 0, True, QColor("#b9770e"))
        self.text(p, b2.left() + 8, b2.top() + 38, tr("polygon layer"), -1.5)
        self.text(p, b2.left() + 8, b2.top() + 54, tr("outside the database"), -1.5)
        self.text(p, b2.left() + 8, b2.top() + 70, tr("(file or project)"), -1.5)

        mods = [
            ("1", tr("Complete surveys"), tr("site + survey + quality + zone")),
            ("2", tr("Control points"), tr("type 1, type 2 and type 3 PCs")),
            ("3", tr("Association"), tr("radius · type · zone · quality")),
            ("4", tr("Summary"), tr("counts per zone and gaps")),
        ]
        y = b1.bottom() + 26
        self.arrow(p, QPointF(b1.center().x(), b1.bottom() + 2), QPointF(x0 + w / 2 - 20, y - 2))
        self.arrow(p, QPointF(b2.center().x(), b2.bottom() + 2), QPointF(x0 + w / 2 + 20, y - 2))
        bh = 40
        for i, (n, t, s) in enumerate(mods):
            br = QRectF(x0 + 14, y, w - 28, bh)
            self.box(p, br, QColor("#f7f7f7"), QColor("#888888"))
            self.dot(p, QPointF(br.left() + 18, br.center().y()), 11, QColor("#5b4a3a"))
            self.text(
                p, br.left() + 7, br.center().y() + 5, n, 0, True, QColor("#ffffff"), Qt.AlignmentFlag.AlignHCenter, 22
            )
            self.text(p, br.left() + 38, br.top() + 17, t, -0.5, True)
            self.text(p, br.left() + 38, br.top() + 33, s, -2, False, C_MUTED)
            y += bh
            if i < 3:
                self.arrow(p, QPointF(br.center().x(), y), QPointF(br.center().x(), y + 10))
                y += 12
        # geopackage (cilindro)
        y += 14
        self.arrow(p, QPointF(x0 + w / 2, y - 14), QPointF(x0 + w / 2, y))
        cyl = QRectF(x0 + w * 0.18, y + 2, w * 0.64, 70)
        p.setPen(QPen(C_PC3, 1.4))
        p.setBrush(QBrush(QColor("#e8f6ee")))
        path = QPainterPath()
        path.moveTo(cyl.left(), cyl.top() + 8)
        path.lineTo(cyl.left(), cyl.bottom() - 8)
        path.arcTo(QRectF(cyl.left(), cyl.bottom() - 16, cyl.width(), 16), 180, 180)
        path.lineTo(cyl.right(), cyl.top() + 8)
        path.arcTo(QRectF(cyl.left(), cyl.top(), cyl.width(), 16), 0, 180)
        p.drawPath(path)
        p.drawEllipse(QRectF(cyl.left(), cyl.top(), cyl.width(), 16))
        self.text(
            p,
            cyl.left(),
            cyl.top() + 40,
            "MS3_plan.gpkg",
            -0.5,
            True,
            C_PC3,
            Qt.AlignmentFlag.AlignHCenter,
            cyl.width(),
        )
        self.text(
            p,
            cyl.left(),
            cyl.top() + 58,
            tr("10 tables + styles + parameters"),
            -2,
            False,
            C_MUTED,
            Qt.AlignmentFlag.AlignHCenter,
            cyl.width(),
        )


# ===========================================================================
class GridFigure(Figure):
    @property
    def title(self) -> str:
        return tr("Grids, radii and type 3 PCs")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cell1, self.cell2, self.diag, self.tol = 1000.0, 500.0, True, 1.05
        self.include_instab, self.tipo3 = False, True

    def set_params(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.update()

    def draw(self, p, r):
        side = min(r.width(), r.height() - 92)
        ox, oy = r.left() + (r.width() - side) / 2, r.top() + 4
        span = 2 * self.cell1
        k = side / span

        def P(x, y):
            return QPointF(ox + x * k, oy + y * k)

        area = QRectF(ox, oy, side, side)
        p.fillRect(area, C_MOPS)
        # MOPS piccola senza PC (in alto a destra)
        c = self.cell1
        mops = QPolygonF(
            [
                P(1.53 * c, 0.05 * c),
                P(1.69 * c, 0.04 * c),
                P(1.71 * c, 0.17 * c),
                P(1.61 * c, 0.21 * c),
                P(1.52 * c, 0.15 * c),
            ]
        )
        p.setPen(QPen(QColor("#8d7b55"), 1))
        p.setBrush(QBrush(C_MOPS2))
        p.drawPolygon(mops)
        # zona instabile (in basso a sinistra)
        inst = QRectF(P(0.08 * self.cell1, 1.08 * self.cell1), P(0.92 * self.cell1, 1.62 * self.cell1))
        p.setPen(QPen(QColor("#d35400"), 1))
        p.setBrush(QBrush(C_INST, Qt.BrushStyle.BDiagPattern))
        p.drawRect(inst)
        p.setBrush(QBrush(QColor(245, 198, 165, 90)))
        p.drawRect(inst)
        # celle
        p.setPen(QPen(QColor("#b9b2a6"), 1, Qt.PenStyle.DotLine))
        n2 = max(1, int(round(span / self.cell2)))
        for i in range(n2 + 1):
            d = i * self.cell2 * k
            if d <= side + 0.5:
                p.drawLine(QPointF(ox + d, oy), QPointF(ox + d, oy + side))
                p.drawLine(QPointF(ox, oy + d), QPointF(ox + side, oy + d))
        p.setPen(QPen(QColor("#5b4a3a"), 2))
        for i in range(3):
            p.drawLine(QPointF(ox + i * side / 2, oy), QPointF(ox + i * side / 2, oy + side))
            p.drawLine(QPointF(ox, oy + i * side / 2), QPointF(ox + side, oy + i * side / 2))

        def in_inst(pt):
            return inst.contains(pt)

        # PC Tipo 2
        y = self.cell2 / 2
        while y < span:
            x = self.cell2 / 2
            while x < span:
                c = P(x, y)
                if in_inst(c) and not self.include_instab:
                    p.setPen(QPen(QColor("#999999"), 1.4))
                    p.drawLine(QPointF(c.x() - 3, c.y() - 3), QPointF(c.x() + 3, c.y() + 3))
                    p.drawLine(QPointF(c.x() - 3, c.y() + 3), QPointF(c.x() + 3, c.y() - 3))
                else:
                    self.dot(p, c, 3.5, C_PC2)
                x += self.cell2
            y += self.cell2
        # PC Tipo 1
        for cx in (0.5, 1.5):
            for cy in (0.5, 1.5):
                c = P(cx * self.cell1, cy * self.cell1)
                if in_inst(c) and not self.include_instab:
                    p.setPen(QPen(QColor("#999999"), 2))
                    p.drawLine(QPointF(c.x() - 5, c.y() - 5), QPointF(c.x() + 5, c.y() + 5))
                    p.drawLine(QPointF(c.x() - 5, c.y() + 5), QPointF(c.x() + 5, c.y() - 5))
                else:
                    self.dot(p, c, 6, C_PC1)
        # PC Tipo 3 (stella)
        if self.tipo3:
            c = P(1.615 * self.cell1, 0.12 * self.cell1)
            star = QPolygonF()
            for i in range(10):
                rr = 7 if i % 2 == 0 else 3
                a = -math.pi / 2 + i * math.pi / 5
                star.append(QPointF(c.x() + rr * math.cos(a), c.y() + rr * math.sin(a)))
            p.setPen(QPen(QColor("#ffffff"), 0.8))
            p.setBrush(QBrush(C_PC3))
            p.drawPolygon(star)
        # raggi
        f = (math.sqrt(2) / 2 if self.diag else 0.5) * self.tol
        r1, r2 = self.cell1 * f, self.cell2 * f
        p.setClipRect(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(C_PC1, 1.5, Qt.PenStyle.DashLine))
        p.drawEllipse(P(1.5 * self.cell1, 1.5 * self.cell1), r1 * k, r1 * k)
        p.setPen(QPen(C_PC2, 1.5, Qt.PenStyle.DashLine))
        c2 = (
            P(self.cell1 + self.cell2 / 2, self.cell2 / 2)
            if self.cell2 < self.cell1
            else P(self.cell1 * 1.5, self.cell1 * 0.5)
        )
        p.drawEllipse(c2, r2 * k, r2 * k)
        p.setClipping(False)

        # legenda
        y = oy + side + 18
        lx = r.left() + 4
        self.dot(p, QPointF(lx + 6, y - 4), 5, C_PC1)
        self.text(p, lx + 16, y, tr("Type 1 PC · radius {0} m").format(f"{r1:.0f}"), -1.5)
        self.dot(p, QPointF(lx + 6, y + 14), 3.5, C_PC2)
        self.text(p, lx + 16, y + 18, tr("Type 2 PC · radius {0} m").format(f"{r2:.0f}"), -1.5)
        p.setPen(QPen(QColor("#ffffff"), 0.8))
        p.setBrush(QBrush(C_PC3))
        p.drawEllipse(QPointF(lx + 6, y + 32), 4.5, 4.5)
        self.text(p, lx + 16, y + 36, tr("Type 3 PC · zone without grid PC"), -1.5)
        p.setPen(QPen(QColor("#d35400"), 1))
        p.setBrush(QBrush(C_INST, Qt.BrushStyle.BDiagPattern))
        p.drawRect(QRectF(lx + 1, y + 45, 11, 9))
        self.text(
            p,
            lx + 16,
            y + 54,
            tr("unstable zone · PCs included") if self.include_instab else tr("unstable zone · PCs excluded (×)"),
            -1.5,
        )


# ===========================================================================
class FamiliesFigure(Figure):
    @property
    def title(self) -> str:
        return tr("Control point families")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pc1, self.pc2 = ["S", "SS", "DH", "MASW"], ["HVSR"]
        self.counts = {}

    def set_types(self, pc1, pc2, counts=None):
        self.pc1, self.pc2 = list(pc1), list(pc2)
        if counts is not None:
            self.counts = counts
        self.update()

    def _panel(self, p, rect, color, title, sub, codes, rad):
        self.box(p, rect, QColor("#fbfbfb"), C_BORDER)
        self.text(p, rect.left() + 10, rect.top() + 20, title, 0, True, color)
        self.text(p, rect.left() + 10, rect.top() + 36, sub, -2, False, C_MUTED)
        c = QPointF(rect.left() + 70, rect.top() + 100)
        p.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 25)))
        p.setPen(QPen(color, 1.3, Qt.PenStyle.DashLine))
        p.drawEllipse(c, rad, rad)
        self.dot(p, c, 6, color)
        # codici intorno
        x = rect.left() + 150
        y = rect.top() + 62
        if not codes:
            self.text(p, x, y + 8, tr("no type"), -1.5, False, C_MUTED)
        for i, code in enumerate(codes[:7]):
            yy = y + i * 21
            p.setPen(QPen(color, 1))
            p.setBrush(QBrush(QColor("#ffffff")))
            p.drawRoundedRect(QRectF(x, yy - 13, 62, 18), 4, 4)
            self.text(p, x, yy + 1, code, -1.5, True, color, Qt.AlignmentFlag.AlignHCenter, 62)
        if len(codes) > 7:
            self.text(p, x, y + 7 * 21, f"+{len(codes) - 7}", -1.5, False, C_MUTED)
        if self.counts:
            n = sum(self.counts.get(c, 0) for c in codes)
            self.text(p, rect.left() + 10, rect.bottom() - 30, f"{n}", 4, True, color)
            self.text(
                p,
                rect.left() + 10,
                rect.bottom() - 12,
                tr("surveys of these types in the database"),
                -2,
                False,
                C_MUTED,
            )

    def draw(self, p, r):
        h = (r.height() - 70) / 2
        self._panel(
            p,
            QRectF(r.left(), r.top() + 4, r.width(), h),
            C_PC1,
            tr("Type 1 PC · wide grid"),
            tr("subsurface model: boreholes, DH, MASW"),
            self.pc1,
            48,
        )
        self._panel(
            p,
            QRectF(r.left(), r.top() + h + 14, r.width(), h),
            C_PC2,
            tr("Type 2 PC · dense grid"),
            tr("lateral variations: HVSR measurements"),
            self.pc2,
            30,
        )
        self.text(
            p,
            r.left(),
            r.bottom() - 34,
            tr("Each PC only counts the surveys of the types of its family: the table checks update this figure."),
            -2,
            False,
            C_MUTED,
            Qt.AlignmentFlag.AlignLeft,
            r.width(),
        )


# ===========================================================================
class CoherenceFigure(Figure):
    @property
    def title(self) -> str:
        return tr("Which surveys are associated")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.filter_q, self.min_q, self.qnd, self.ind_instab = True, 1, 3, False

    def set_params(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.update()

    def draw(self, p, r):
        top = r.top() + 4
        H = 230
        left = QRectF(r.left(), top, r.width() * 0.56, H)
        right = QRectF(left.right(), top, r.width() - left.width(), H)
        p.setPen(QPen(QColor("#8d7b55"), 1))
        p.setBrush(QBrush(C_MOPS))
        p.drawRect(left)
        p.setBrush(QBrush(C_MOPS2))
        p.drawRect(right)
        pc = QPointF(left.left() + 118, top + H * 0.42)
        inst = QRectF(pc.x() - 74, pc.y() + 28, 62, 48)
        p.setPen(QPen(QColor("#d35400"), 1))
        p.setBrush(QBrush(C_INST, Qt.BrushStyle.BDiagPattern))
        p.drawRect(inst)
        self.text(p, left.left() + 6, top + 16, tr("MOPS 2001"), -2, True, QColor("#8d7b55"))
        self.text(p, right.left() + 6, top + 16, tr("MOPS 2002"), -2, True, QColor("#6b8f4e"))
        self.text(p, inst.left() + 3, inst.top() + 12, tr("unstable"), -2.5, True, QColor("#d35400"))

        rad = 84
        p.setPen(QPen(C_PC1, 1.4, Qt.PenStyle.DashLine))
        p.setBrush(QBrush(QColor(192, 57, 43, 18)))
        p.drawEllipse(pc, rad, rad)
        self.dot(p, pc, 6.5, C_PC1)
        self.text(p, pc.x() + 9, pc.y() + 4, "PC", -1.5, True, C_PC1)

        q_ok = (not self.filter_q) or self.qnd <= self.min_q
        inds = [
            ("A", QPointF(pc.x() - 40, pc.y() - 34), True, tr("same MOPS, high quality")),
            ("B", QPointF(left.right() + 12, pc.y() - 22), False, tr("within the radius but different MOPS")),
            ("C", QPointF(left.left() + 14, top + 30), False, tr("same MOPS but outside the radius")),
            (
                "D",
                QPointF(pc.x() + 14, pc.y() + 48),
                q_ok,
                tr("attend_mis missing → {0}").format(
                    {1: tr("High"), 2: tr("Medium"), 3: tr("Low")}.get(self.qnd, tr("excluded"))
                ),
            ),
            (
                "E",
                QPointF(pc.x() - 40, pc.y() + 56),
                self.ind_instab and False,
                tr("unstable zone") if not self.ind_instab else tr("unstable ≠ PC zone"),
            ),
        ]
        for lab, c, ok, _ in inds:
            p.setPen(QPen(QColor("#ffffff"), 1))
            p.setBrush(QBrush(QColor("#34495e")))
            p.drawRect(QRectF(c.x() - 4.5, c.y() - 4.5, 9, 9))
            self.text(p, c.x() + 7, c.y() - 2, lab, -1.5, True)
            if ok:
                p.setPen(QPen(C_PC3, 1.4))
                p.drawLine(c, pc)
        # elenco
        y = top + H + 24
        for lab, _c, ok, why in inds:
            self.mark(p, QPointF(r.left() + 8, y - 4), ok)
            self.text(p, r.left() + 22, y, f"{lab} – {why}", -1.5)
            y += 20
        self.text(
            p,
            r.left(),
            y + 10,
            tr(
                "A survey counts if it is within the radius, of the right type, in the same zone as the PC and of sufficient quality."
            ),
            -2,
            False,
            C_MUTED,
            Qt.AlignmentFlag.AlignLeft,
            r.width(),
        )


# ===========================================================================
class OutputFigure(Figure):
    @property
    def title(self) -> str:
        return tr("Zones colored by number of surveys")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ref = "S"

    def set_ref(self, ref):
        self.ref = ref
        self.update()

    def draw(self, p, r):
        top = r.top() + 6
        W = r.width()
        # mosaico di zone
        polys = [
            ([(0, 0), (0.45, 0), (0.38, 0.42), (0, 0.5)], 0),
            ([(0.45, 0), (1, 0), (1, 0.3), (0.6, 0.38), (0.38, 0.42)], 2),
            ([(0, 0.5), (0.38, 0.42), (0.5, 0.75), (0.3, 1), (0, 1)], 1),
            ([(0.38, 0.42), (0.6, 0.38), (0.75, 0.7), (0.5, 0.75)], 4),
            ([(0.6, 0.38), (1, 0.3), (1, 0.8), (0.75, 0.7)], 3),
            ([(0.5, 0.75), (0.75, 0.7), (1, 0.8), (1, 1), (0.3, 1)], 0),
        ]
        H = 210
        for pts, cls in polys:
            poly = QPolygonF([QPointF(r.left() + x * W, top + y * H) for x, y in pts])
            p.setPen(QPen(QColor("#333333"), 0.8))
            p.setBrush(QBrush(QColor(SCALE[cls])))
            p.drawPolygon(poly)
            c = poly.boundingRect().center()
            self.text(
                p,
                c.x() - 10,
                c.y() + 5,
                str(cls) if cls < 4 else ">3",
                0,
                True,
                QColor("#ffffff"),
                Qt.AlignmentFlag.AlignHCenter,
                20,
            )
        y = top + H + 22
        self.text(p, r.left(), y, tr("Field n{0}: surveys associated per zone").format(self.ref), -1.5, True)
        y += 6
        y += 10
        labels = ["0", "1", "2", "3", ">3"]
        bw = W / 5
        for i, (col, lab) in enumerate(zip(SCALE, labels, strict=True)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(col)))
            p.drawRect(QRectF(r.left() + i * bw, y, bw - 2, 12))
            self.text(p, r.left() + i * bw, y + 28, lab, -2, False, C_TXT, Qt.AlignmentFlag.AlignHCenter, bw)
        y += 60
        self.text(
            p,
            r.left(),
            y,
            tr(
                "Red zones (0) have no surveys of the chosen type: there you need existing data or new surveys. "
                "The GeoPackage holds one style for each type (nS, nDH, nHVSR…) to choose in QGIS."
            ),
            -2,
            False,
            C_MUTED,
            Qt.AlignmentFlag.AlignLeft,
            W,
        )
