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

"""HTML writer of the survey report: filterable tables and SVG charts in a single self-contained page."""

import base64
import itertools
import math
from html import escape
from pathlib import Path
from typing import TypeGuard

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QLocale

from . import texts
from .lithology import PATTERN_TILES, SOLID, ZONE_COLORS, lithology_color, pattern_id, pattern_path
from .model import (
    ChartGroup,
    ColumnItem,
    ColumnLabel,
    ProfileItem,
    ReportData,
    ValueItem,
    format_value,
    nice_step,
    ticks,
)

ZONE_HATCH_PATTERN = "sw-tz-retino"  # cross hatch of the Tipo_z drawn on a white background (2099)


def _pattern_dom_id(pid: str) -> str:
    return "ret-" + "".join(ch if ch.isalnum() else "_" for ch in pid)


def _pattern_defs() -> str:
    """Hidden SVG block with the hatch tiles (PNG images), to be inserted once in the page."""
    parts = []
    for pid, (w, h) in PATTERN_TILES.items():
        data = base64.b64encode(pattern_path(pid).read_bytes()).decode("ascii")
        parts.append(
            f'<pattern id="{_pattern_dom_id(pid)}" width="{w}" height="{h}" patternUnits="userSpaceOnUse">'
            f'<image width="{w}" height="{h}" href="data:image/png;base64,{data}"/></pattern>'
        )
    parts.append(
        f'<pattern id="{ZONE_HATCH_PATTERN}" width="22" height="22" patternUnits="userSpaceOnUse" '
        'patternTransform="scale(.7)">'
        f'<path d="M0 0L10 10M11.5 21L21.5 11" stroke="#{ZONE_COLORS["2099"]}" stroke-width="2.4" fill="none"/>'
        "</pattern>"
    )
    return (
        '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
        + "".join(parts)
        + "</defs></svg>"
    )


def _has_hatch(pid: str | None) -> TypeGuard[str]:
    return pid is not None and pid != SOLID and pid in PATTERN_TILES


def _fill_svg(code: str | None, x, y, w, h) -> str:
    """SVG rectangles of a lithology: background colour and hatch pattern above it."""
    pid = pattern_id(code)
    out = f'<rect x="{x}" y="{y:.1f}" width="{w}" height="{h:.1f}" fill="#{lithology_color(code)}" class="strato"/>'
    if _has_hatch(pid):
        out += f'<rect x="{x}" y="{y:.1f}" width="{w}" height="{h:.1f}" fill="url(#{_pattern_dom_id(pid)})"/>'
    return out


def _svg_title(label: ColumnLabel | str, xc: float) -> str:
    if isinstance(label, ColumnLabel):  # SMS: box with the Tipo_z colour, bold Tipo_z, grey survey id
        text = str(label.zone)
        w = len(text) * 7.2
        x0 = xc - (w + 40) / 2.0
        if label.hatched:
            box = (
                f'<rect x="{x0:.1f}" y="3" width="32" height="24" fill="#fff" stroke="#222" stroke-width="1"/>'
                f'<rect x="{x0:.1f}" y="3" width="32" height="24" fill="url(#{ZONE_HATCH_PATTERN})" stroke="#222" '
                'stroke-width="1"/>'
            )
        else:
            box = (
                f'<rect x="{x0:.1f}" y="3" width="32" height="24" fill="#{label.color}" stroke="#222" '
                'stroke-width="1"/>'
            )
        return (
            box
            + f'<text x="{x0 + 40:.1f}" y="20" class="tit">{escape(text)}</text>'
            + f'<text x="{xc:.1f}" y="40" class="tit2" text-anchor="middle">({escape(label.survey_id)})</text>'
        )
    return "".join(
        f'<text x="{xc:.1f}" y="{13 + 12 * k}" class="tit" text-anchor="middle">{escape(line)}</text>'
        for k, line in enumerate(label.split("\n"))
    )


def _wave_coords(x0, x1, yb, amp=6.5):
    """Wavy base of the column: (right y, [(c1x, c1y, c2x, c2y, x, y) x 2]) from x1 to x0."""
    w = (x1 - x0) / 2.0
    xm = x1 - w
    y_dx, y_m, y_sx = yb - amp * 0.4, yb + amp * 0.6, yb - amp * 0.2
    return y_dx, [
        (x1 - w * 0.4, y_dx + amp * 2.2, xm + w * 0.5, yb - amp * 1.4, xm, y_m),
        (xm - w * 0.5, yb + amp * 2.0, x0 + w * 0.4, yb - amp * 1.6, x0, y_sx),
    ]


def _wavy_base(x0, x1, yb, amp=6.5):
    """Shaped base of the column for SVG: (starting y on the right, 'C..' segments towards the left)."""
    y_dx, curves = _wave_coords(x0, x1, yb, amp)
    return y_dx, "".join("C{:.1f} {:.1f} {:.1f} {:.1f} {:.1f} {:.1f}".format(*c) for c in curves)


def _svg_lithology(item: ColumnItem, axis_max: float | None, clip_ids) -> str:
    """Stratigraphic column: one coloured rectangle per stratum, depth downwards."""
    W, H, sx, top, bottom = 200, 408, 52, 52, 16
    ph = H - top - bottom
    amax = axis_max or item.depth
    sc = ph / amax
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{escape(item.survey_id)}">'
    ]
    p.append(_svg_title(item.label, sx + 50))
    for t in ticks(0, amax):
        y = top + t * sc
        p.append(f'<line x1="{sx - 4}" y1="{y:.1f}" x2="{sx + 100}" y2="{y:.1f}" class="grid"/>')
        p.append(f'<text x="{sx - 7}" y="{y + 3:.1f}" class="asse" text-anchor="end">{format_value(t)}</text>')
    clip_id = next(clip_ids)
    yb = top + sum(seg.thickness for seg in item.segments) * sc  # base of the column
    wave = _wavy_base(sx, sx + 100, yb)
    outline = f"M{sx} {top}H{sx + 100}V{wave[0]:.1f}{wave[1]}Z"
    p.append(f'<clipPath id="cl{clip_id}"><path d="{outline}"/></clipPath><g clip-path="url(#cl{clip_id})">')
    y = top
    for i, seg in enumerate(item.segments):
        h = seg.thickness * sc
        if not seg.gap:
            extra = 16 if i == len(item.segments) - 1 else 0  # colour and pattern fill up to the wavy base
            p.append(_fill_svg(seg.code, sx, y, 100, h + extra))
            if h >= 11:
                if _has_hatch(pattern_id(seg.code)):  # label on a light box, readable above the pattern
                    w = len(seg.label) * 5.0 + 8
                    p.append(
                        f'<rect x="{sx + 50 - w / 2:.1f}" y="{y + h / 2 - 5.5:.1f}" width="{w:.1f}" height="11" '
                        'rx="2" fill="#fff" fill-opacity=".8"/>'
                    )
                p.append(
                    f'<text x="{sx + 50}" y="{y + h / 2 + 3:.1f}" text-anchor="middle" class="lbl" '
                    f'style="fill:#222">{escape(seg.label)}</text>'
                )
        y += h
    p.append("</g>")
    p.append(f'<path d="{outline}" fill="none" stroke="#2b2f36" stroke-width="1.2" stroke-linejoin="round"/>')
    p.append(f'<line x1="{sx}" y1="{top}" x2="{sx}" y2="{top + ph}" class="asseline"/>')
    p.append(_depth_label(top + ph / 2))
    p.append("</svg>")
    return "".join(p)


def _depth_label(yc: float) -> str:
    return (
        f'<text x="10" y="{yc:.1f}" class="asse" transform="rotate(-90 10 {yc:.1f})" text-anchor="middle">'
        f"{escape(texts.depth_axis_label())}</text>"
    )


def _axis_title(group: ChartGroup) -> str:
    return group.param + (f" ({group.unit})" if group.unit else "")


def _svg_profile(item: ProfileItem, group: ChartGroup, axis_max: float | None) -> str:
    """Stepped profile: value on the abscissa, depth (downwards) on the ordinate."""
    W, H, left, right, top, bottom = 220, 408, 52, 14, 52, 44
    pw, ph = W - left - right, H - top - bottom
    values = [q[0] for q in item.points if q is not None]
    vmin = 0.0 if min(values) >= 0 else min(values)
    vmax = max(values)
    if vmax <= vmin:
        vmax = vmin + 1.0
    step = nice_step(vmax - vmin)
    vmax = vmin + math.ceil((vmax - vmin) / step - 1e-9) * step  # margin up to the next tick
    amax = axis_max or item.depth

    def X(v):
        return left + (v - vmin) / (vmax - vmin) * pw

    def Y(d):
        return top + d / amax * ph

    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{escape(item.survey_id)}">'
    ]
    p.append(_svg_title(item.label, left + pw / 2.0))
    for t in ticks(0, amax):
        p.append(f'<line x1="{left}" y1="{Y(t):.1f}" x2="{left + pw}" y2="{Y(t):.1f}" class="grid"/>')
        p.append(f'<text x="{left - 5}" y="{Y(t) + 3:.1f}" class="asse" text-anchor="end">{format_value(t)}</text>')
    for t in ticks(vmin, vmax):
        p.append(f'<line x1="{X(t):.1f}" y1="{top}" x2="{X(t):.1f}" y2="{top + ph}" class="grid"/>')
        p.append(
            f'<text x="{X(t):.1f}" y="{top + ph + 12}" class="asse" text-anchor="middle">{format_value(t)}</text>'
        )
    stretches, current = [], []
    for q in item.points:  # None = line break
        if q is None:
            if current:
                stretches.append(current)
            current = []
        else:
            current.append(q)
    if current:
        stretches.append(current)
    for stretch in stretches:
        pts = " ".join(f"{X(v):.1f},{Y(d):.1f}" for v, d in stretch)
        p.append(f'<polyline fill="none" class="curva" points="{pts}"/>')
    p.append(f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" fill="none" class="asseline"/>')
    p.append(
        f'<text x="{left + pw / 2.0:.1f}" y="{H - 8}" class="asse" text-anchor="middle">'
        f"{escape(_axis_title(group))}</text>"
    )
    p.append(_depth_label(top + ph / 2))
    p.append("</svg>")
    return "".join(p)


def _svg_values(group: ChartGroup) -> str:
    """Horizontal bars, one per survey."""
    items: list[ValueItem] = group.items
    sx, rh, top, bottom, bw, right = 250, 22, 34, 38, 480, 70
    W, H = sx + bw + right, top + rh * len(items) + bottom
    vmax = max(it.value for it in items)
    vmin = min(0.0, min(it.value for it in items))
    if vmax <= vmin:
        vmax = vmin + 1.0
    step = nice_step(vmax - vmin)
    vmax = vmin + math.ceil((vmax - vmin) / step - 1e-9) * step

    def X(v):
        return sx + (v - vmin) / (vmax - vmin) * bw

    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{escape(texts.chart_title(group))}">'
    ]
    for t in ticks(vmin, vmax):
        p.append(f'<line x1="{X(t):.1f}" y1="{top}" x2="{X(t):.1f}" y2="{top + rh * len(items)}" class="grid"/>')
        p.append(f'<text x="{X(t):.1f}" y="{top - 6}" class="asse" text-anchor="middle">{format_value(t)}</text>')
    for i, it in enumerate(items):
        y = top + i * rh
        p.append(
            f'<text x="{sx - 6}" y="{y + rh / 2 + 3:.1f}" class="asse" text-anchor="end">{escape(it.label)}</text>'
        )
        x0, x1 = sorted((X(0.0), X(it.value)))
        p.append(
            f'<rect x="{x0:.1f}" y="{y + 3:.1f}" width="{max(x1 - x0, 0.0):.1f}" height="{rh - 6}" class="barra"/>'
        )
        p.append(f'<text x="{x1 + 4:.1f}" y="{y + rh / 2 + 3:.1f}" class="lbl">{format_value(it.value)}</text>')
    p.append(
        f'<text x="{sx + bw / 2.0:.1f}" y="{H - 10}" class="asse" text-anchor="middle">'
        f"{escape(_axis_title(group))}</text>"
    )
    p.append("</svg>")
    return "".join(p)


CSS_HTML = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1d2733;--mut:#5b6773;--bd:#c9d1d9;--hd:#305496;--hf:#fff;--warn:#fff4d6;--grid:#d8dee4;--curva:#1f4e79;--barra:#4472c4;--sint:#e8f1fb;--misb:#fde2e2;--misf:#9b1c1c}
@media (prefers-color-scheme:dark){:root{--bg:#14181d;--fg:#e4e8ec;--mut:#9aa6b2;--bd:#3a444e;--hd:#274472;--warn:#4a3d12;--grid:#2e3640;--curva:#6fb0ee;--barra:#5b8fd6;--sint:#1e3350;--misb:#4a1c1c;--misf:#ffb4b4}}
body{margin:0;padding:24px;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px;border-bottom:1px solid var(--bd);padding-bottom:4px}h3{font-size:14px;margin:18px 0 6px}
tr.mis td{background:var(--misb);color:var(--misf);font-weight:700}tr.sint td{background:var(--sint);font-weight:700}
.sub{color:var(--mut);margin:0 0 12px}nav a{margin-right:14px;color:var(--hd)}
.scroll{overflow:auto;max-height:70vh;border:1px solid var(--bd);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th{position:sticky;top:0;background:var(--hd);color:var(--hf);padding:6px 8px;text-align:left;white-space:nowrap}
td{padding:4px 8px;border-top:1px solid var(--bd);vertical-align:top}td.warn{background:var(--warn)}
input.f{margin:6px 0;padding:4px 8px;width:260px;border:1px solid var(--bd);border-radius:4px;background:var(--bg);color:var(--fg)}
.griglia{display:flex;flex-wrap:wrap;gap:12px}.fig{border:1px solid var(--bd);border-radius:6px;padding:4px;background:var(--bg)}
svg text{fill:var(--fg);font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.tit{font-size:12px;font-weight:700}.tit2{font-size:9px;font-weight:400;fill:#8c949c}.asse{font-size:10px}.lbl{font-size:9px}
.grid{stroke:var(--grid);stroke-width:1}.asseline{stroke:var(--mut);stroke-width:1}
.strato{stroke:#404040;stroke-width:1}.ret{opacity:.85}.curva{stroke:var(--curva);stroke-width:2}.barra{fill:var(--barra)}
.leg td.sw{width:44px}.leg svg{vertical-align:middle}
"""

JS_HTML = (
    "function filtra(i,id){var q=i.value.toLowerCase();document.querySelectorAll('#'+id+' tbody tr')"
    ".forEach(function(r){r.style.display=r.textContent.toLowerCase().indexOf(q)<0?'none':''})}"
)


def _table(
    table_id: str,
    headers: list[str],
    rows: list[list],
    warn_last: bool = False,
    row_classes: list[str] | None = None,
) -> str:
    """Filterable table. Cells are formatted by texts.format_cell; the last column gets the "warn" class
    when non-empty if warn_last; row_classes holds the CSS class of each row."""
    out = [
        f'<input class="f" type="search" placeholder="{escape(texts.filter_placeholder())}" '
        f"oninput=\"filtra(this,'{table_id}')\">",
        f'<div class="scroll"><table id="{table_id}"><thead><tr>',
        "".join(f"<th>{escape(h)}</th>" for h in headers),
        "</tr></thead><tbody>",
    ]
    for i, row in enumerate(rows):
        cells = []
        for j, value in enumerate(row):
            text = texts.format_cell(value)
            cls = ' class="warn"' if (warn_last and j == len(row) - 1 and text) else ""
            cells.append(f"<td{cls}>{escape(text)}</td>")
        row_cls = row_classes[i] if row_classes else ""
        out.append("<tr{}>{}</tr>".format(f' class="{row_cls}"' if row_cls else "", "".join(cells)))
    out.append("</tbody></table></div>")
    return "".join(out)


def _legend_table(report: ReportData) -> str:
    headers = texts.legend_headers()
    out = [
        '<div class="scroll"><table class="leg"><thead><tr>',
        "".join(f"<th>{escape(h)}</th>" for h in headers),
        "</tr></thead><tbody>",
    ]
    for code, description, pid in report.legend_rows:
        hatch = f'<rect width="34" height="18" fill="url(#{_pattern_dom_id(pid)})"/>' if _has_hatch(pid) else ""
        swatch = (
            f'<svg width="34" height="18" viewBox="0 0 34 18"><rect width="34" height="18" '
            f'fill="#{lithology_color(code)}" stroke="#404040"/>{hatch}</svg>'
        )
        out.append(
            f'<tr><td>{escape(str(code))}</td><td>{escape(description or "")}</td><td class="sw">{swatch}</td>'
            f"<td>{escape(texts.pattern_text(pid))}</td></tr>"
        )
    out.append("</tbody></table></div>")
    return "".join(out)


def _chart_section(report: ReportData, common_scale: bool, clip_ids) -> list[str]:
    out = []
    for group in report.charts:
        out.append(f"<h3>{escape(texts.chart_title(group))}</h3>")
        if group.mode == "values":
            out.append(f'<div class="fig">{_svg_values(group)}</div>')
            continue
        axis_max = max(it.depth for it in group.items) if common_scale else None
        out.append('<div class="griglia">')
        for it in group.items:
            svg = (
                _svg_lithology(it, axis_max, clip_ids)
                if group.mode == "lithology"
                else _svg_profile(it, group, axis_max)
            )
            out.append(f'<div class="fig">{svg}</div>')
        out.append("</div>")
    return out


def write_html(path: Path, report: ReportData, title: str, common_scale: bool) -> None:
    """Write a self-contained HTML page (filterable tables and SVG charts), with no dependencies."""
    titles = texts.section_titles()
    nav = texts.nav_labels()
    lang = QgsSettings().value("locale/userLocale", QLocale().name())[0:2]
    clip_ids = itertools.count(1)

    has_identical = report.identical_rows is not None
    sections = ["summary"]
    if has_identical:
        sections.append("identical")
    if report.sms_rows:
        sections.append("sms-zone")
    if report.layer_param_rows:
        sections.append("layer-params")
    if report.vs_rows:
        sections.append("vs-category")
    sections.append("data")
    if report.charts:
        sections.append("charts")
    if report.legend_rows:
        sections.append("legend")

    h = [
        f'<!DOCTYPE html><html lang="{escape(lang)}"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(title)}</title><style>{CSS_HTML}</style></head><body>",
        _pattern_defs(),
        f"<h1>{escape(title)}</h1>",
        f'<p class="sub">{escape(texts.report_subtitle(len(report.summary_rows), len(report.data_rows), report.n_anomalies))}</p>',
        "<nav>" + "".join(f'<a href="#{a}">{escape(nav[a])}</a>' for a in sections) + "</nav>",
    ]

    def heading(anchor: str) -> str:
        return f'<h2 id="{anchor}">{escape(titles[anchor])}</h2>'

    h.append(heading("summary"))
    h.append(_table("t_summary", texts.summary_headers(report.with_zone), report.summary_rows, warn_last=True))

    if has_identical:
        h.append(heading("identical"))
        h.append(
            f'<p class="sub">{escape(texts.identical_subtitle(report.n_identical_groups, report.identical_tolerance))}</p>'
        )
        if report.identical_rows:
            h.append(
                _table(
                    "t_identical",
                    texts.identical_headers(report.with_zone, report.identical_tolerance),
                    report.identical_rows,
                )
            )
        else:
            h.append(f"<p>{escape(texts.no_identical_text())}</p>")

    if report.sms_rows:
        h.append(heading("sms-zone"))
        h.append(f'<p class="sub">{escape(texts.sms_zone_subtitle(report.n_zones_with_excess, report.n_excess))}</p>')
        h.append(_table("t_sms_zone", texts.sms_zone_headers(), [texts.sms_row_cells(r) for r in report.sms_rows]))

    if report.layer_param_rows:
        h.append(heading("layer-params"))
        h.append(f'<p class="sub">{escape(texts.layer_params_subtitle())}</p>')
        h.append(_table("t_layer_params", texts.layer_param_headers(), report.layer_param_rows))

    if report.vs_rows:
        h.append(heading("vs-category"))
        h.append(f'<p class="sub">{escape(texts.vs_subtitle(report.n_vs_missing))}</p>')
        classes = ["mis" if r.missing else "sint" if r.kind != "layer" else "" for r in report.vs_rows]
        h.append(
            _table(
                "t_vs",
                texts.vs_headers(),
                [texts.vs_row_cells(r) for r in report.vs_rows],
                row_classes=classes,
            )
        )

    h.append(heading("data"))
    h.append(_table("t_data", texts.data_headers(), report.data_rows, warn_last=True))

    if report.charts:
        h.append(heading("charts"))
        h.extend(_chart_section(report, common_scale, clip_ids))

    if report.legend_rows:
        h.append(heading("legend"))
        h.append(_legend_table(report))

    h.append(f"<script>{JS_HTML}</script></body></html>")
    Path(path).write_text("".join(h), encoding="utf-8")
