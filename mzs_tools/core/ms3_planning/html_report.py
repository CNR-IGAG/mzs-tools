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

"""MS3 survey planning: self-contained HTML report (tables, SVG charts and SVG maps, no external libraries).

Reports the steps of the Control Point workflow of Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E.,
Ortolano, G. & Catalano, S. (2026), "Python modules for GIS-based planning of Level 3 Seismic Microzonation
investigation campaigns", https://doi.org/10.5281/zenodo.18214590.
Pure Python plus QGIS geometries: safe to run in a worker thread.
"""

import datetime
import html
import math
from collections import Counter, defaultdict
from pathlib import Path

from qgis.core import Qgis, QgsGeometry, QgsRectangle, QgsSettings
from qgis.PyQt.QtCore import QCoreApplication, QLocale

from .model import (
    ALGORITHM_CITATION,
    ALGORITHM_DOI,
    NO_QUALITY,
    PARAMS_TABLE,
    QUALITY_LABELS,
    TABLES,
    ZONE_INSTAB,
    ZONE_STAB,
    AssociatedPoint,
    PlanningResult,
    ZoneSummary,
)


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


COL = {
    "pc1": "#C0392B",
    "pc2": "#2980B9",
    "pc3": "#27AE60",
    "area": "#5b4a3a",
    "Alta": "#27AE60",
    "Media": "#F1C40F",
    "Bassa": "#E74C3C",
    "ND": "#95A5A6",
    "STAB": "#8d7b55",
    "INSTAB": "#d35400",
}
SCALE = ["#E74C3C", "#F39C12", "#F1C40F", "#27AE60", "#2980B9"]
TYPE_COLORS = [
    "#C0392B",
    "#2980B9",
    "#27AE60",
    "#8E44AD",
    "#D35400",
    "#16A085",
    "#7F8C8D",
    "#F39C12",
    "#2C3E50",
    "#E84393",
]
QUALITY_KEYS = (QUALITY_LABELS[1], QUALITY_LABELS[2], QUALITY_LABELS[3], NO_QUALITY)
MAX_UNCOVERED_ROWS = 60


def e(x) -> str:
    """HTML-escape any value (None becomes an empty string)."""
    return html.escape("" if x is None else str(x))


def num(x, dec: int = 0) -> str:
    """Locale-aware number formatting; None gives an en dash."""
    if x is None:
        return "–"
    return QLocale().toString(float(x), "f", dec)


def scale_color(n) -> str:
    if n is None:
        return "#D5D8DC"
    return SCALE[min(max(int(n), 0), 4)]


# ======================================================================
# SVG charts
# ======================================================================
def _labels() -> dict[str, str]:
    """Escaped translated labels used inside f-strings (tr() calls must stay outside f-strings)."""
    return {
        "No data.": e(tr("No data.")),
        "Summary": e(tr("Summary")),
        "Input data": e(tr("Input data")),
        "1 · Complete survey layers": e(tr("1 · Complete survey layers")),
        "Type": e(tr("Type")),
        "Family": e(tr("Family")),
        "N.": e(tr("N.")),
        "in the area": e(tr("in the area")),
        "High": e(tr("High")),
        "Medium": e(tr("Medium")),
        "Low": e(tr("Low")),
        "n.a.": e(tr("n.a.")),
        "outside zones": e(tr("outside zones")),
        "Used for": e(tr("Used for")),
        "not used": e(tr("not used")),
        "2 · Control Point network": e(tr("2 · Control Point network")),
        "Grid": e(tr("Grid")),
        "Type 3": e(tr("Type 3")),
        "Total": e(tr("Total")),
        "PC Type 1": e(tr("PC Type 1")),
        "PC Type 2": e(tr("PC Type 2")),
        "Control Points map": e(tr("Control Points map")),
        "3 · Association of surveys to PCs": e(tr("3 · Association of surveys to PCs")),
        "Surveys in the DB": e(tr("Surveys in the DB")),
        "Associated to at least one PC": e(tr("Associated to at least one PC")),
        "PC Type 1 – associated surveys": e(tr("PC Type 1 – associated surveys")),
        "PC Type 2 – associated surveys": e(tr("PC Type 2 – associated surveys")),
        "4 · Summary by zone": e(tr("4 · Summary by zone")),
        "Unstable zones": e(tr("Unstable zones")),
        "Guidance for the survey campaign": e(tr("Guidance for the survey campaign")),
        "PC type": e(tr("PC type")),
        "Zone": e(tr("Zone")),
        "GeoPackage contents": e(tr("GeoPackage contents")),
        "Table": e(tr("Table")),
        "Records": e(tr("Records")),
        "Content": e(tr("Content")),
        "parameters used, date and version": e(tr("parameters used, date and version")),
        "styles: one for each nXXX field": e(tr("styles: one for each nXXX field")),
        "Parameters used": e(tr("Parameters used")),
        "Citation of the algorithms.": e(tr("Citation of the algorithms.")),
        "Integrated in MzS Tools by G. Cosentino and F. Pennica.": e(
            tr("Integrated in MzS Tools by G. Cosentino and F. Pennica.")
        ),
    }


def bar_chart(rows, series, colors, title="", width=640, bar_h=22, label_w=110, unit="") -> str:
    """Stacked horizontal bars. rows: [(label, {series: value})]."""
    L = _labels()
    if not rows:
        return f"<p class='muted'>{L['No data.']}</p>"
    vmax = max(sum(v.get(s, 0) for s in series) for _, v in rows) or 1
    plot_w = width - label_w - 60
    h = len(rows) * (bar_h + 6) + 46
    out = [f"<svg class='chart' viewBox='0 0 {width} {h}' width='100%' role='img'>"]
    if title:
        out.append(f"<text x='0' y='14' class='ct'>{e(title)}</text>")
    y = 26
    for lab, vals in rows:
        out.append(f"<text x='{label_w - 6}' y='{y + bar_h * 0.7}' text-anchor='end' class='cl'>{e(lab)}</text>")
        x = label_w
        tot = 0
        for s in series:
            v = vals.get(s, 0)
            if v:
                w = v / vmax * plot_w
                out.append(
                    f"<rect x='{x:.1f}' y='{y}' width='{w:.1f}' height='{bar_h}' "
                    f"fill='{colors.get(s, '#888')}'><title>{e(lab)} · {e(s)}: {v}</title></rect>"
                )
                x += w
                tot += v
        out.append(f"<text x='{x + 5:.1f}' y='{y + bar_h * 0.7}' class='cv'>{num(tot)}{e(unit)}</text>")
        y += bar_h + 6
    # legend
    if len(series) > 1:
        lx = label_w
        for s in series:
            out.append(
                f"<rect x='{lx}' y='{y + 6}' width='11' height='11' fill='{colors.get(s, '#888')}'/>"
                f"<text x='{lx + 15}' y='{y + 16}' class='cl'>{e(s)}</text>"
            )
            lx += 15 + 8 * len(str(s)) + 22
    out.append("</svg>")
    return "".join(out)


def column_chart(cats, series, colors, title="", width=640, height=230) -> str:
    """Grouped columns. cats: labels; series: {name: [values]}."""
    names = list(series)
    vmax = max([max(v) for v in series.values() if v] + [1])
    left, bottom, top = 40, 40, 44
    pw, ph = width - left - 10, height - bottom - top
    gw = pw / max(1, len(cats))
    bw = min(34, gw / (len(names) + 1))
    out = [f"<svg class='chart' viewBox='0 0 {width} {height}' width='100%' role='img'>"]
    if title:
        out.append(f"<text x='0' y='14' class='ct'>{e(title)}</text>")
    for i in range(5):
        v = vmax * i / 4
        y = top + ph - ph * i / 4
        out.append(
            f"<line x1='{left}' x2='{width - 10}' y1='{y:.1f}' y2='{y:.1f}' class='grid'/>"
            f"<text x='{left - 6}' y='{y + 4:.1f}' text-anchor='end' class='cl'>{num(v)}</text>"
        )
    for ci, cat in enumerate(cats):
        x0 = left + ci * gw + (gw - bw * len(names)) / 2
        for si, n in enumerate(names):
            v = series[n][ci]
            hh = v / vmax * ph
            x = x0 + si * bw
            out.append(
                f"<rect x='{x:.1f}' y='{top + ph - hh:.1f}' width='{bw - 3:.1f}' height='{hh:.1f}' "
                f"fill='{colors[n]}'><title>{e(n)} · {e(cat)}: {v}</title></rect>"
            )
            if v:
                out.append(
                    f"<text x='{x + (bw - 3) / 2:.1f}' y='{top + ph - hh - 4:.1f}' "
                    f"text-anchor='middle' class='cv'>{v}</text>"
                )
        out.append(
            f"<text x='{left + ci * gw + gw / 2:.1f}' y='{top + ph + 16}' text-anchor='middle' class='cl'>{e(cat)}</text>"
        )
    lx = left
    for n in names:
        out.append(
            f"<rect x='{lx}' y='{height - 14}' width='11' height='11' fill='{colors[n]}'/>"
            f"<text x='{lx + 15}' y='{height - 4}' class='cl'>{e(n)}</text>"
        )
        lx += 15 + 7 * len(n) + 24
    out.append("</svg>")
    return "".join(out)


# ======================================================================
# SVG maps
# ======================================================================
class SvgMap:
    def __init__(self, extent: QgsRectangle, width: int = 640):
        ext = QgsGeometry.fromRect(extent).buffer(max(extent.width(), extent.height()) * 0.03, 1).boundingBox()
        self.ext = ext
        self.w = width
        self.k = width / max(ext.width(), 1e-9)
        self.h = max(120, ext.height() * self.k)
        self.tol = max(ext.width(), ext.height()) / 900.0
        self.items: list[str] = []

    def xy(self, p):
        return ((p.x() - self.ext.xMinimum()) * self.k, (self.ext.yMaximum() - p.y()) * self.k)

    def _rings_path(self, g: QgsGeometry) -> str:
        if g.type() == Qgis.GeometryType.Polygon:
            g = g.simplify(self.tol)
        if g is None or g.isNull() or g.isEmpty():
            return ""
        polys = g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()]
        d = []
        for poly in polys:
            for ring in poly:
                if len(ring) < 3:
                    continue
                pts = [self.xy(p) for p in ring]
                d.append("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
        return "".join(d)

    def polygon(self, g, fill, stroke="#333", sw=0.6, opacity=1.0, tip=""):
        d = self._rings_path(g)
        if d:
            t = f"<title>{e(tip)}</title>" if tip else ""
            self.items.append(
                f"<path d='{d}' fill='{fill}' fill-opacity='{opacity}' stroke='{stroke}' "
                f"stroke-width='{sw}' fill-rule='evenodd'>{t}</path>"
            )

    def line(self, g, color, sw=1.2, tip=""):
        lines = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
        for ln in lines:
            if len(ln) < 2:
                continue
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (self.xy(p) for p in ln))
            t = f"<title>{e(tip)}</title>" if tip else ""
            self.items.append(
                f"<polyline points='{pts}' fill='none' stroke='{color}' stroke-width='{sw}'>{t}</polyline>"
            )

    def point(self, g, color, r=3.0, stroke="#fff", tip="", shape="circle"):
        if g.isMultipart():
            pts = g.asMultiPoint()
            if not pts:
                return
            p = pts[0]
        else:
            p = g.asPoint()
        x, y = self.xy(p)
        t = f"<title>{e(tip)}</title>" if tip else ""
        if shape == "square":
            self.items.append(
                f"<rect x='{x - r:.1f}' y='{y - r:.1f}' width='{2 * r:.1f}' height='{2 * r:.1f}' "
                f"fill='{color}' stroke='{stroke}' stroke-width='0.7'>{t}</rect>"
            )
        elif shape == "star":
            pts = []
            for i in range(10):
                rr = r * 1.6 if i % 2 == 0 else r * 0.7
                a = -math.pi / 2 + i * math.pi / 5
                pts.append(f"{x + rr * math.cos(a):.1f},{y + rr * math.sin(a):.1f}")
            self.items.append(
                f"<polygon points='{' '.join(pts)}' fill='{color}' stroke='{stroke}' stroke-width='0.6'>{t}</polygon>"
            )
        else:
            self.items.append(
                f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{r}' fill='{color}' stroke='{stroke}' "
                f"stroke-width='0.7'>{t}</circle>"
            )

    def svg(self, legend=None, scalebar=True) -> str:
        out = [
            f"<svg class='map' viewBox='0 0 {self.w} {self.h + 4:.0f}' width='100%' style='max-height:560px' role='img'>",
            f"<rect width='{self.w}' height='{self.h:.0f}' fill='#fbfaf6'/>",
        ]
        out += self.items
        if scalebar:
            target = self.ext.width() / 5
            mag = 10 ** math.floor(math.log10(target))
            length = max(m * mag for m in (1, 2, 5) if m * mag <= target)
            px = length * self.k
            y = self.h - 14
            label = tr("{0} km").format(num(length / 1000, 1)) if length >= 1000 else tr("{0} m").format(num(length))
            out.append(
                f"<rect x='12' y='{y - 12:.0f}' width='{px + 16:.0f}' height='22' fill='#fff' fill-opacity='0.8'/>"
                f"<line x1='20' x2='{20 + px:.1f}' y1='{y:.0f}' y2='{y:.0f}' stroke='#333' stroke-width='2'/>"
                f"<text x='{20 + px / 2:.1f}' y='{y - 4:.0f}' text-anchor='middle' class='ml'>{e(label)}</text>"
            )
            out.append(
                f"<g transform='translate({self.w - 26},{22})'><path d='M0,14 L6,-6 L12,14 L6,9 Z' fill='#333'/>"
                f"<text x='6' y='-9' text-anchor='middle' class='ml'>N</text></g>"
            )
        out.append("</svg>")
        if legend:
            out.append("<div class='legend'>")
            for kind, color, lab in legend:
                cls = {"box": "sw", "line": "ln", "dot": "dt"}[kind]
                out.append(f"<span><i class='{cls}' style='background:{color}'></i>{e(lab)}</span>")
            out.append("</div>")
        return "<div class='mapbox'>" + "".join(out) + "</div>"


# ======================================================================
# Statistics
# ======================================================================
def _zone_count(z: ZoneSummary, field: str) -> int:
    """Count of a zone summary for a style field (`nTOT` or `n<type>`)."""
    return z.total if field == "nTOT" else z.counts.get(field[1:], 0)


def _area_km2(z: ZoneSummary) -> float:
    return z.geom.area() / 1e6 if z.geom is not None and not z.geom.isNull() else 0.0


def _stats(result: PlanningResult) -> dict:
    area_g = result.area.geom
    eng = QgsGeometry.createGeometryEngine(area_g.constGet())
    eng.prepareGeometry()

    tipi_rows: dict[str, dict] = defaultdict(
        lambda: {
            "fam": "",
            "n": 0,
            "in_area": 0,
            "Alta": 0,
            "Media": 0,
            "Bassa": 0,
            "ND": 0,
            "STAB": 0,
            "INSTAB": 0,
            "NDz": 0,
        }
    )
    for fam, surveys in ((tr("Point"), result.point_surveys), (tr("Line"), result.line_surveys)):
        for cs in surveys:
            r = tipi_rows[cs.survey.type]
            r["fam"] = fam
            r["n"] += 1
            if eng.intersects(cs.survey.geom.constGet()):
                r["in_area"] += 1
            r[cs.quality_label or NO_QUALITY] += 1
            r["NDz" if cs.zone not in (ZONE_STAB, ZONE_INSTAB) else cs.zone] += 1

    assoc_ids: dict[str, set[str]] = {"1": set(), "2": set()}
    pc_dist: dict[str, Counter] = {}
    uncovered: dict[str, list] = {}
    n_assoc: dict[str, int] = {}
    for key, assoc in (("1", result.assoc1), ("2", result.assoc2)):
        dist: Counter = Counter()
        unc = []
        for ap in assoc:
            dist[min(ap.total, 4)] += 1
            assoc_ids[key].update(ap.survey_ids)
            if ap.total == 0:
                p = _point_of(ap)
                unc.append((ap.point.pc_type, p.x(), p.y(), ap.point.tipo_z or ap.point.tipo_i or "–"))
        pc_dist[key] = dist
        uncovered[key] = unc
        n_assoc[key] = len(assoc)

    pc_types = {
        "1": Counter(pc.pc_type for pc in result.pc1),
        "2": Counter(pc.pc_type for pc in result.pc2),
    }

    type_by_id = {cs.survey.survey_id: cs.survey.type for cs in (*result.point_surveys, *result.line_surveys)}
    assoc_by_type: Counter = Counter()
    for i in assoc_ids["1"] | assoc_ids["2"]:
        assoc_by_type[type_by_id.get(i, "?")] += 1

    return {
        "crs": result.input.crs,
        "area_g": area_g,
        "tipi": dict(tipi_rows),
        "pc_dist": pc_dist,
        "uncovered": uncovered,
        "n_assoc": n_assoc,
        "pc_types": pc_types,
        "assoc_by_type": assoc_by_type,
    }


def _point_of(ap: AssociatedPoint):
    g = ap.point.geom
    return g.asMultiPoint()[0] if g.isMultipart() else g.asPoint()


# ======================================================================
# Report maps
# ======================================================================
def _base_map(result: PlanningResult, st: dict) -> SvgMap:
    m = SvgMap(st["area_g"].boundingBox())
    for z in result.clipped_stab:
        m.polygon(z.geom, "#f1ead8", "#b9ab8a", 0.4, tip=f"Tipo_z {z.value or ''}")
    for z in result.clipped_instab:
        m.polygon(z.geom, "#f5c6a5", "#d35400", 0.5, 0.8, tip=f"Tipo_i {z.value or ''}")
    m.polygon(st["area_g"], "none", COL["area"], 1.6)
    return m


def map_pc(result: PlanningResult, st: dict) -> str:
    m = _base_map(result, st)
    for cs in result.line_surveys:
        m.line(cs.survey.geom, "#7f8c8d", 1.0, tip=f"{cs.survey.survey_id} {cs.survey.type}")
    for pc in result.pc2:
        if pc.pc_type == "2":
            m.point(pc.geom, COL["pc2"], 2.4, tip=tr("PC Type 2"))
    for pc in result.pc1:
        if pc.pc_type == "1":
            m.point(pc.geom, COL["pc1"], 4.2, tip=tr("PC Type 1"))
        elif pc.pc_type == "3":
            m.point(pc.geom, COL["pc3"], 2.6, tip=tr("PC Type 3 · Tipo_z {0}").format(pc.tipo_z or ""), shape="star")
    for cs in result.point_surveys:
        m.point(
            cs.survey.geom,
            "#34495e",
            1.6,
            stroke="none",
            tip=f"{cs.survey.survey_id} {cs.survey.type}",
            shape="square",
        )
    return m.svg(
        [
            ("box", "#f1ead8", tr("MOPS")),
            ("box", "#f5c6a5", tr("unstable zones")),
            ("dot", COL["pc1"], tr("PC Type 1")),
            ("dot", COL["pc2"], tr("PC Type 2")),
            ("dot", COL["pc3"], tr("PC Type 3")),
            ("dot", "#34495e", tr("surveys")),
            ("line", "#7f8c8d", tr("line surveys")),
        ]
    )


def map_assoc(result: PlanningResult, st: dict, key: str) -> str:
    m = _base_map(result, st)
    for ap in result.assoc1 if key == "1" else result.assoc2:
        m.point(
            ap.point.geom,
            scale_color(ap.total),
            4.4 if key == "1" else 3.4,
            stroke="#333",
            tip=tr("PC Type {0} · {1} surveys · {2}").format(ap.point.pc_type, ap.total, ",".join(ap.survey_ids)),
        )
    return m.svg(
        [
            ("dot", SCALE[0], tr("0 surveys")),
            ("dot", SCALE[1], "1"),
            ("dot", SCALE[2], "2"),
            ("dot", SCALE[3], "3"),
            ("dot", SCALE[4], ">3"),
        ]
    )


def map_zones(result: PlanningResult, st: dict, field: str) -> str:
    m = SvgMap(st["area_g"].boundingBox())
    for zones in (result.zones_stab, result.zones_instab):
        for z in zones:
            if z.geom is None or z.geom.isNull():
                continue
            v = _zone_count(z, field)
            m.polygon(z.geom, scale_color(v), "#333", 0.5, tip=f"{z.value}: {field} = {v}")
    m.polygon(st["area_g"], "none", COL["area"], 1.6)
    return m.svg(
        [
            ("box", SCALE[0], tr("0 = gap")),
            ("box", SCALE[1], "1"),
            ("box", SCALE[2], "2"),
            ("box", SCALE[3], "3"),
            ("box", SCALE[4], ">3"),
        ]
    )


# ======================================================================
CSS = """
body{font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#2c3e50;
max-width:1040px;margin:0 auto;padding:24px 28px 60px;line-height:1.5;background:#fff}
h1{font-size:26px;margin:0 0 2px}h2{font-size:20px;margin:38px 0 8px;padding-bottom:4px;
border-bottom:2px solid #5b4a3a}h3{font-size:16px;margin:22px 0 6px}
.sub{color:#777;margin:0 0 18px}.muted{color:#888}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.card{border:1px solid #e1ddd3;border-radius:8px;padding:10px 12px;background:#fbfaf6}
.card b{display:block;font-size:26px}.card span{color:#666;font-size:13px}
table{border-collapse:collapse;width:100%;margin:8px 0 14px;font-size:13.5px}
th,td{border-bottom:1px solid #e5e5e5;padding:5px 8px;text-align:left}
th{background:#f4f1ea;font-weight:600}td.n,th.n{text-align:right}
.step{display:flex;gap:12px;align-items:flex-start;background:#f7f7f7;border-left:4px solid #5b4a3a;
padding:10px 14px;margin:10px 0;border-radius:4px}
.step .k{background:#5b4a3a;color:#fff;border-radius:50%;width:26px;height:26px;flex:none;
text-align:center;font-weight:bold;line-height:26px}
.warn{background:#fff6e5;border:1px solid #f0c36d;padding:8px 12px;border-radius:4px}
.ok{background:#eaf7ee;border:1px solid #9ed3ae;padding:8px 12px;border-radius:4px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}
svg text{font-family:inherit}.ct{font-weight:600;font-size:13px;fill:#2c3e50}
.cl{font-size:11px;fill:#444}.ml{font-size:15px;fill:#333}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;margin:4px 0 10px}.legend i{display:inline-block;vertical-align:middle;margin-right:5px}.legend .sw{width:13px;height:13px;border:1px solid #555}.legend .dt{width:11px;height:11px;border-radius:50%}.legend .ln{width:16px;height:3px}.cv{font-size:11px;fill:#222;font-weight:600}
.grid{stroke:#e5e5e5}.map{border:1px solid #ddd;border-radius:6px;background:#fff}
.cite{font-size:13px;color:#555;border-top:1px solid #ddd;margin-top:40px;padding-top:10px}
code{background:#f4f4f4;padding:1px 4px;border-radius:3px}
@media print{h2{page-break-before:auto}.map,.chart{page-break-inside:avoid}}
"""


def _b(x) -> str:
    return f"<b>{e(x)}</b>"


def _code(x) -> str:
    return f"<code>{e(x)}</code>"


def _table_descriptions() -> dict[str, str]:
    return {
        "indagini_puntuali_complete": tr("point surveys with site, quality and zone"),
        "indagini_lineari_complete": tr("line surveys with site, quality and zone"),
        "pc_tipo1": tr("Type 1 grid and Type 3 PCs"),
        "pc_tipo2": tr("Type 2 grid and Type 3 PCs"),
        "pc_associati_tipo1": tr("Type 1 PCs with nXXX counts, id_indagini, quality"),
        "pc_associati_tipo2": tr("Type 2 PCs with nXXX counts, id_indagini, quality"),
        "report_mops": tr("table of counts per Tipo_z"),
        "report_instab": tr("table of counts per Tipo_i"),
        "zone_stabili_report": tr("MOPS dissolved by Tipo_z with counts"),
        "zone_instabili_report": tr("unstable zones dissolved by Tipo_i with counts"),
    }


def _table_counts(result: PlanningResult) -> dict[str, int]:
    return {
        "indagini_puntuali_complete": len(result.point_surveys),
        "indagini_lineari_complete": len(result.line_surveys),
        "pc_tipo1": len(result.pc1),
        "pc_tipo2": len(result.pc2),
        "pc_associati_tipo1": len(result.assoc1),
        "pc_associati_tipo2": len(result.assoc2),
        "report_mops": len(result.report_mops),
        "report_instab": len(result.report_instab),
        "zone_stabili_report": len(result.zones_stab),
        "zone_instabili_report": len(result.zones_instab),
    }


def write_html_report(result: PlanningResult, path: Path) -> Path:
    """Write the self-contained HTML report of a planning run to `path` and return it."""
    path = Path(path)
    L = _labels()
    st = _stats(result)
    p = result.params
    inp = result.input
    tipi = result.types
    t1 = sorted(result.types_pc1)
    t2 = sorted(result.types_pc2)
    n_ind = inp.n_point_surveys_db + inp.n_line_surveys_db
    n_in_area = sum(r["in_area"] for r in st["tipi"].values())
    n1, n2 = st["n_assoc"]["1"], st["n_assoc"]["2"]
    unc1, unc2 = st["uncovered"]["1"], st["uncovered"]["2"]
    field = result.style_field
    ref = field[1:]
    zone_gap = [z for z in result.zones_stab if _zone_count(z, field) == 0]
    qlab = {1: tr("High"), 2: tr("Medium"), 3: tr("Low")}
    qnd = p.missing_quality
    r_f = (math.sqrt(2) / 2 if p.use_diagonal else 0.5) * p.tolerance
    radius_kind = tr("half diagonal") if p.use_diagonal else tr("half side")
    comune = ", ".join(inp.comuni)
    now = datetime.datetime.now()
    when = now.strftime("%Y-%m-%d %H:%M")
    lang = QgsSettings().value("locale/userLocale", QLocale().name())[0:2]
    yes, no = tr("yes"), tr("no")

    title = tr("MS3 survey planning – {0}").format(comune or tr("project"))
    H = [
        f'<!DOCTYPE html><html lang="{e(lang)}"><head><meta charset="utf-8">'
        f"<title>{e(title)}</title><style>{CSS}</style></head><body>"
    ]
    H.append(f"<h1>{e(title)}</h1>")
    sub = tr("Report generated by MzS Tools on {0}").format(when)
    if result.duration_s > 0:
        sub += " · " + tr("duration {0} s").format(num(result.duration_s, 1))
    H.append(f"<p class='sub'>{e(sub)}</p>")

    # ---------------------------------------------------------- summary
    H.append(f"<h2 id='summary'>{L['Summary']}</h2><div class='cards'>")
    cards = (
        (n_ind, tr("surveys in the database")),
        (n_in_area, tr("surveys in the MS3 area")),
        (n1, tr("Type 1 PCs (with Type 3)")),
        (len(unc1), tr("Type 1 PCs without surveys")),
        (n2, tr("Type 2 PCs (with Type 3)")),
        (len(unc2), tr("Type 2 PCs without surveys")),
        (len(zone_gap), tr("MOPS without {0} surveys").format(ref)),
    )
    for v, lab in cards:
        H.append(f"<div class='card'><b>{num(v)}</b><span>{e(lab)}</span></div>")
    H.append("</div>")
    p1 = 100 * (n1 - len(unc1)) / max(1, n1)
    p2 = 100 * (n2 - len(unc2)) / max(1, n2)
    H.append(
        "<p>"
        + e(
            tr(
                "{0}% of the Type 1 PCs and {1}% of the Type 2 PCs have at least one associated survey. PCs left without surveys and MOPS shown in red in the maps indicate where to recover existing data or plan new surveys."
            ).format(num(p1), num(p2))
        )
        + "</p>"
    )

    # ---------------------------------------------------------- input data
    H.append(f"<h2 id='input'>{L['Input data']}</h2><table>")
    input_rows = (
        (tr("Municipality"), comune),
        (tr("MzS Tools database version"), inp.db_version),
        (
            tr("MS3 study area"),
            tr("{0} ({1}) – {2} km²").format(result.area.name, result.area.source, num(st["area_g"].area() / 1e6, 2)),
        ),
        (
            tr("Zones"),
            ", ".join(inp.zone_tables)
            + " "
            + tr("({0} stable, {1} unstable)").format(len(inp.stab_zones), len(inp.instab_zones)),
        ),
        (tr("Sites"), tr("{0} point, {1} line").format(inp.n_point_sites, inp.n_line_sites)),
        (tr("Surveys"), tr("{0} point, {1} line").format(inp.n_point_surveys_db, inp.n_line_surveys_db)),
        (
            tr("Surveys discarded"),
            tr("{0} without site, {1} without id").format(
                sum(inp.dropped_no_site.values()), sum(inp.dropped_no_id.values())
            ),
        ),
        (tr("Coordinate reference system"), st["crs"].authid()),
        (tr("Results GeoPackage"), str(result.gpkg_path) if result.gpkg_path else "–"),
    )
    for k, v in input_rows:
        H.append(f"<tr><th style='width:210px'>{e(k)}</th><td>{e(v)}</td></tr>")
    H.append("</table>")

    # ---------------------------------------------------------- module 1
    H.append(f"<h2 id='module1'>{L['1 · Complete survey layers']}</h2>")
    H.append(
        "<div class='step'><div class='k'>1</div><div>"
        + tr(
            "Each survey of the {0} and {1} tables receives the geometry of its site ({2} / {3}), the quality (worst class of {4} among its parameters) and the Level 1 zone it falls in (INSTAB prevails over STAB; ND if outside the zones)."
        ).format(
            _code("indagini_puntuali"),
            _code("indagini_lineari"),
            _code("id_spu"),
            _code("id_sln"),
            _code("attend_mis"),
        )
        + "</div></div>"
    )
    if qnd in (1, 2, 3):
        H.append(
            "<p>"
            + tr("Surveys without {0}: considered of quality {1}.").format(_code("attend_mis"), _b(qlab[qnd]))
            + "</p>"
        )
    else:
        H.append("<p>" + tr("Surveys without {0}: {1}.").format(_code("attend_mis"), _b(tr("excluded"))) + "</p>")
    H.append(
        f"<table><tr><th>{L['Type']}</th><th>{L['Family']}</th><th class='n'>{L['N.']}</th>"
        f"<th class='n'>{L['in the area']}</th>"
        f"<th class='n'>{L['High']}</th><th class='n'>{L['Medium']}</th><th class='n'>{L['Low']}</th>"
        f"<th class='n'>{L['n.a.']}</th>"
        f"<th class='n'>STAB</th><th class='n'>INSTAB</th><th class='n'>{L['outside zones']}</th>"
        f"<th>{L['Used for']}</th></tr>"
    )
    by_n = sorted(st["tipi"], key=lambda x: -st["tipi"][x]["n"])
    for t in by_n:
        r = st["tipi"][t]
        uso = ", ".join(e(x) for x, ok in ((tr("PC Type 1"), t in t1), (tr("PC Type 2"), t in t2)) if ok) or (
            f"<span class='muted'>{L['not used']}</span>"
        )
        H.append(
            f"<tr><td><b>{e(t)}</b></td><td>{e(r['fam'])}</td><td class='n'>{r['n']}</td>"
            f"<td class='n'>{r['in_area']}</td><td class='n'>{r['Alta']}</td><td class='n'>{r['Media']}</td>"
            f"<td class='n'>{r['Bassa']}</td><td class='n'>{r['ND']}</td><td class='n'>{r['STAB']}</td>"
            f"<td class='n'>{r['INSTAB']}</td><td class='n'>{r['NDz']}</td><td>{uso}</td></tr>"
        )
    H.append("</table>")
    q_names = {"Alta": tr("High"), "Media": tr("Medium"), "Bassa": tr("Low"), "ND": tr("n.a.")}
    rows = [(t, {q_names[q]: st["tipi"][t][q] for q in QUALITY_KEYS}) for t in by_n]
    H.append(
        bar_chart(
            rows,
            [q_names[q] for q in QUALITY_KEYS],
            {q_names[q]: COL[q] for q in QUALITY_KEYS},
            tr("Surveys by type and quality (attend_mis)"),
        )
    )

    # ---------------------------------------------------------- module 2
    pt1, pt2 = st["pc_types"]["1"], st["pc_types"]["2"]
    H.append(f"<h2 id='module2'>{L['2 · Control Point network']}</h2>")
    step2 = tr(
        "Two regular grids were built over the study area: cell size {0} m for Type 1 PCs and {1} m for Type 2 PCs. Each cell centre falling inside the area becomes a PC{2}."
    ).format(_b(num(p.cell1)), _b(num(p.cell2)), "" if p.pc_in_instab else e(tr(", except those in unstable zones")))
    if p.add_type3:
        step2 += " " + e(tr("Each zone without a grid PC receives a Type 3 PC (point inside the polygon)."))
    H.append(f"<div class='step'><div class='k'>2</div><div>{step2}</div></div>")
    H.append(
        f"<table><tr><th></th><th class='n'>{L['Grid']}</th><th class='n'>{L['Type 3']}</th>"
        f"<th class='n'>{L['Total']}</th></tr>"
        f"<tr><td>{L['PC Type 1']}</td><td class='n'>{pt1.get('1', 0)}</td><td class='n'>{pt1.get('3', 0)}</td>"
        f"<td class='n'>{sum(pt1.values())}</td></tr>"
        f"<tr><td>{L['PC Type 2']}</td><td class='n'>{pt2.get('2', 0)}</td><td class='n'>{pt2.get('3', 0)}</td>"
        f"<td class='n'>{sum(pt2.values())}</td></tr></table>"
    )
    if pt1.get("3", 0) > 2 * max(1, pt1.get("1", 0)):
        H.append(
            "<p class='warn'>"
            + e(
                tr(
                    "Type 3 PCs are many more than grid PCs: the MOPS are fragmented into many small polygons compared to the {0} m cell size. Consider a finer grid or a merged zoning."
                ).format(num(p.cell1))
            )
            + "</p>"
        )
    H.append(f"<h3>{L['Control Points map']}</h3>" + map_pc(result, st))

    # ---------------------------------------------------------- module 3
    H.append(f"<h2 id='module3'>{L['3 · Association of surveys to PCs']}</h2>")
    if p.filter_quality:
        quality_txt = tr("has quality {0}").format(qlab[p.min_quality]) + (
            " " + tr("or better") if p.min_quality > 1 else ""
        )
    else:
        quality_txt = tr("has any quality")
    step3 = tr(
        "A survey is associated to a PC if: it is of a type of its family (Type 1: {0}; Type 2: {1}); it is closer to the PC than the search radius ({2} m for Type 1, {3} m for Type 2, {4} of the cell × {5}); it falls in the same zone as the PC; it {6}{7}."
    ).format(
        _b(", ".join(t1) or "–"),
        _b(", ".join(t2) or "–"),
        _b(num(p.cell1 * r_f)),
        _b(num(p.cell2 * r_f)),
        e(radius_kind),
        e(num(p.tolerance, 2)),
        e(quality_txt),
        "" if p.surveys_in_instab else e("; " + tr("it is not in an unstable zone")),
    )
    H.append(f"<div class='step'><div class='k'>3</div><div>{step3}</div></div>")
    H.append(
        f"<table><tr><th>{L['Type']}</th><th class='n'>{L['Surveys in the DB']}</th>"
        f"<th class='n'>{L['Associated to at least one PC']}</th><th class='n'>%</th></tr>"
    )
    for t in sorted(set(t1) | set(t2)):
        n = st["tipi"].get(t, {}).get("n", 0)
        a = st["assoc_by_type"].get(t, 0)
        H.append(
            f"<tr><td><b>{e(t)}</b></td><td class='n'>{n}</td><td class='n'>{a}</td>"
            f"<td class='n'>{num(100 * a / n) if n else '–'}</td></tr>"
        )
    H.append("</table>")
    cats = ["0", "1", "2", "3", ">3"]
    s1, s2 = tr("PC Type 1"), tr("PC Type 2")
    H.append(
        column_chart(
            cats,
            {
                s1: [st["pc_dist"]["1"].get(i, 0) for i in range(5)],
                s2: [st["pc_dist"]["2"].get(i, 0) for i in range(5)],
            },
            {s1: COL["pc1"], s2: COL["pc2"]},
            tr("Number of PCs by number of associated surveys"),
        )
    )
    H.append(
        f"<div class='grid2'><div><h3>{L['PC Type 1 – associated surveys']}</h3>"
        + map_assoc(result, st, "1")
        + f"</div><div><h3>{L['PC Type 2 – associated surveys']}</h3>"
        + map_assoc(result, st, "2")
        + "</div></div>"
    )

    # ---------------------------------------------------------- module 4
    H.append(f"<h2 id='module4'>{L['4 · Summary by zone']}</h2>")
    H.append(
        "<div class='step'><div class='k'>4</div><div>"
        + tr(
            "The ids of the surveys associated to the PCs are collected by zone type ({0} for MOPS, {1} for unstable zones), without double counting. Zones are clipped to the study area and dissolved by type. The map uses the field {2}."
        ).format(_code("Tipo_z"), _code("Tipo_i"), _b(field))
        + "</div></div>"
    )
    H.append(
        "<table><tr><th>Tipo_z</th><th class='n'>km²</th>"
        + "".join(f"<th class='n'>n{e(t)}</th>" for t in tipi)
        + "<th class='n'>nTOT</th></tr>"
    )
    for z in result.zones_stab:
        H.append(
            f"<tr><td><b>{e(z.value)}</b></td><td class='n'>{num(_area_km2(z), 2)}</td>"
            + "".join(
                f"<td class='n' style='background:{scale_color(z.counts.get(t, 0))}22'>{z.counts.get(t, 0)}</td>"
                for t in tipi
            )
            + f"<td class='n'><b>{z.total}</b></td></tr>"
        )
    H.append("</table>")
    rows = [(str(z.value), {t: z.counts.get(t, 0) for t in tipi}) for z in result.zones_stab]
    H.append(
        bar_chart(
            rows,
            tipi,
            {t: TYPE_COLORS[i % len(TYPE_COLORS)] for i, t in enumerate(tipi)},
            tr("Associated surveys by MOPS and type"),
        )
    )
    if result.zones_instab:
        H.append(
            f"<h3>{L['Unstable zones']}</h3><table><tr><th>Tipo_i</th><th class='n'>km²</th><th class='n'>nTOT</th></tr>"
        )
        for z in result.zones_instab:
            H.append(
                f"<tr><td>{e(z.value)}</td><td class='n'>{num(_area_km2(z), 2)}</td><td class='n'>{z.total}</td></tr>"
            )
        H.append("</table>")
    map_title = e(tr("Zones map by {0}").format(field))
    H.append(f"<h3>{map_title}</h3>" + map_zones(result, st, field))

    # ---------------------------------------------------------- campaign
    H.append(f"<h2 id='campaign'>{L['Guidance for the survey campaign']}</h2>")
    if zone_gap:
        zones_txt = ", ".join(f"<b>{e(z.value)}</b> ({num(_area_km2(z), 2)} km²)" for z in zone_gap)
        H.append(
            "<p class='warn'>"
            + tr("{0} MOPS have no associated {1} surveys: {2}.").format(_b(len(zone_gap)), e(ref), zones_txt)
            + "</p>"
        )
    else:
        H.append(
            "<p class='ok'>"
            + e(tr("All the MOPS in the area have at least one associated {0} survey.").format(ref))
            + "</p>"
        )
    H.append(
        "<p>"
        + tr(
            "Type 1 PCs without surveys: {0} (for boreholes, DH, MASW…) · Type 2 PCs without surveys: {1} (for HVSR). Each uncovered PC marks a neighbourhood where to look for existing data or place a new survey. The number is indicative: nearby PCs in the same zone can be covered by a single survey."
        ).format(_b(len(unc1)), _b(len(unc2)))
        + "</p>"
    )
    for key, unc in (("1", unc1), ("2", unc2)):
        if not unc:
            continue
        unc_title = e(tr("Type {0} PCs without surveys ({1})").format(key, len(unc)))
        H.append(
            f"<h3>{unc_title}</h3><table><tr><th>#</th>"
            f"<th>{L['PC type']}</th><th class='n'>X</th><th class='n'>Y</th><th>{L['Zone']}</th></tr>"
        )
        for i, (tpc, x, y, z) in enumerate(unc[:MAX_UNCOVERED_ROWS], 1):
            H.append(
                f"<tr><td>{i}</td><td>{e(tpc)}</td><td class='n'>{num(x)}</td><td class='n'>{num(y)}</td><td>{e(z)}</td></tr>"
            )
        H.append("</table>")
        if len(unc) > MAX_UNCOVERED_ROWS:
            H.append(
                "<p class='muted'>"
                + tr("… and {0} more: see the table {1} (empty id_indagini).").format(
                    len(unc) - MAX_UNCOVERED_ROWS, _code(f"pc_associati_tipo{key}")
                )
                + "</p>"
            )

    # ---------------------------------------------------------- geopackage
    H.append(
        f"<h2 id='geopackage'>{L['GeoPackage contents']}</h2><table><tr><th>{L['Table']}</th>"
        f"<th class='n'>{L['Records']}</th><th>{L['Content']}</th></tr>"
    )
    desc = _table_descriptions()
    counts = _table_counts(result)
    written = set(result.tables_written) if result.tables_written else set(TABLES)
    for name in TABLES:
        if name in written:
            H.append(
                f"<tr><td>{_code(name)}</td><td class='n'>{counts[name]}</td><td>{e(desc.get(name, ''))}</td></tr>"
            )
    H.append(
        f"<tr><td>{_code(PARAMS_TABLE)}</td><td class='n'></td><td>{L['parameters used, date and version']}</td></tr>"
    )
    H.append(
        f"<tr><td>{_code('layer_styles')}</td><td class='n'></td><td>{L['styles: one for each nXXX field']}</td></tr>"
    )
    H.append("</table>")

    # ---------------------------------------------------------- parameters
    H.append(f"<h2 id='parameters'>{L['Parameters used']}</h2><table>")
    if p.filter_quality:
        quality_filter = tr("quality ≤ {0} ({1})").format(p.min_quality, qlab[p.min_quality])
    else:
        quality_filter = tr("none")
    params_rows = (
        (tr("Study zones"), ", ".join(inp.zone_tables)),
        (tr("Cell size Type 1 / Type 2 PCs"), f"{num(p.cell1)} m / {num(p.cell2)} m"),
        (tr("PCs in unstable zones"), yes if p.pc_in_instab else no),
        (tr("Type 3 PCs"), yes if p.add_type3 else no),
        (tr("Types for Type 1 PCs"), ", ".join(t1)),
        (tr("Types for Type 2 PCs"), ", ".join(t2)),
        (tr("Quality filter"), quality_filter),
        (tr("Surveys without attend_mis"), qlab.get(qnd, tr("excluded"))),
        (tr("Search radius"), f"{radius_kind} × {num(p.tolerance, 2)}"),
        (tr("Surveys in unstable zones"), tr("considered") if p.surveys_in_instab else tr("excluded")),
        (tr("Symbology field"), field),
    )
    for k, v in params_rows:
        H.append(f"<tr><th style='width:260px'>{e(k)}</th><td>{e(v)}</td></tr>")
    H.append("</table>")

    # ---------------------------------------------------------- citation
    H.append(
        f"<div class='cite' id='citation'><b>{L['Citation of the algorithms.']}</b> {e(ALGORITHM_CITATION)} "
        f"<a href='{e(ALGORITHM_DOI)}'>{e(ALGORITHM_DOI)}</a><br>"
        f"{L['Integrated in MzS Tools by G. Cosentino and F. Pennica.']}</div>"
    )
    H.append("</body></html>")
    path.write_text("".join(H), encoding="utf-8")
    return path
