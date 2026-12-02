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

"""Self-contained HTML report builder of the project dashboard (pure Python, no qgis/Qt imports)."""

import base64
import html

from .stats_model import CheckResult

REPORT_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  color: #202020; background: #f3f5f8; margin: 0; padding: 24px 12px 48px; line-height: 1.45;
}
main { max-width: 960px; margin: 0 auto; }
header.report {
  background: linear-gradient(135deg, #2c7bb6, #1a5a8a); color: #fff; border-radius: 10px;
  padding: 22px 26px; margin-bottom: 18px; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
}
header.report h1 { margin: 0 0 4px; font-size: 1.7em; font-weight: 650; }
header.report p { margin: 0; opacity: 0.88; font-size: 0.95em; }
section.card {
  background: #fff; border: 1px solid #dde2e8; border-radius: 10px; padding: 16px 22px 18px;
  margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06); overflow-x: auto;
}
section.card > h2 {
  margin: 0 0 12px; padding-bottom: 6px; font-size: 1.15em; color: #1a5a8a; border-bottom: 2px solid #e6ebf1;
}
table { border-collapse: collapse; width: 100%; }
table.kv th, table.kv td { text-align: left; padding: 5px 10px; border-bottom: 1px solid #edf0f4; vertical-align: top; }
table.kv th { width: 34%; font-weight: 600; color: #6b6b6b; }
.kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 10px; margin: 6px 0 12px; }
.kpi {
  display: flex; flex-direction: column; border: 1px solid #dde2e8; border-left: 4px solid #2c7bb6;
  border-radius: 6px; padding: 8px 12px; background: #fafbfc;
}
.kpi b { font-size: 1.5em; font-weight: 650; }
.kpi span { color: #6b6b6b; font-size: 0.85em; }
.progress { display: grid; grid-template-columns: 200px 1fr 130px; gap: 12px; align-items: center; margin: 7px 0; }
.progress .pname { font-weight: 600; }
.progress .pdetail { color: #6b6b6b; font-size: 0.85em; }
.bar { background: #e6ebf1; border-radius: 6px; height: 14px; overflow: hidden; }
.bar > div { height: 100%; border-radius: 6px; background: #9e9e9e; }
.bar > div.ok { background: #1a9641; }
.bar > div.partial { background: #f39c12; }
.bar > div.none { background: #d7191c; }
figure { margin: 14px 0; }
figure img { width: 100%; max-width: 100%; height: auto; border: 1px solid #edf0f4; border-radius: 6px; background: #fff; }
figcaption { color: #6b6b6b; font-size: 0.85em; margin-top: 4px; text-align: center; }
table.checks th {
  text-align: left; padding: 7px 10px; background: #eef2f6; color: #3c4650; font-size: 0.85em;
  border-bottom: 2px solid #d5dce4;
}
table.checks td { padding: 7px 10px; border-bottom: 1px solid #edf0f4; vertical-align: top; }
table.checks td.status { white-space: nowrap; font-weight: 600; }
table.checks td.level { white-space: nowrap; color: #6b6b6b; }
table.checks ul { margin: 0; padding-left: 18px; font-size: 0.88em; }
table.checks li.more { color: #6b6b6b; font-style: italic; list-style: none; margin-left: -18px; }
.sev { display: inline-block; margin-left: 6px; padding: 0 7px; border-radius: 9px; color: #fff; font-size: 0.72em; vertical-align: middle; }
.sev-error .sev { background: #d7191c; }
.sev-warning .sev { background: #f39c12; }
.sev-info .sev { background: #2c7bb6; }
.ref { display: block; color: #6b6b6b; font-size: 0.8em; }
tr.status-pass td.status { color: #1a9641; }
tr.status-not_run td.status { color: #9e9e9e; }
tr.status-fail.sev-error td.status { color: #d7191c; }
tr.status-fail.sev-warning td.status { color: #f39c12; }
tr.status-fail.sev-info td.status { color: #2c7bb6; }
tr.status-fail.sev-error { background: #fdf3f3; }
tr.status-fail.sev-warning { background: #fffaf0; }
tr.status-not_run { color: #8a8a8a; }
.notice {
  background: #fff6e0; color: #5c4400; border: 1px solid #f3c06b; border-left: 6px solid #f39c12;
  border-radius: 8px; padding: 12px 18px; margin-bottom: 16px;
}
.notice p { margin: 6px 0 0; }
@media print { body { background: #fff; padding: 0; } section.card { box-shadow: none; break-inside: avoid; } }
"""


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


class HtmlReportBuilder:
    """Accumulates report parts and renders a self-contained HTML document."""

    def __init__(self, title: str, subtitle: str):
        self._title = title
        self._subtitle = subtitle
        self._parts: list[str] = []
        self._open = False

    def _append(self, fragment: str) -> None:
        self._parts.append(fragment)

    def add_section(self, title: str) -> None:
        self._close_section()
        self._append(f'<section class="card">\n<h2>{_esc(title)}</h2>')
        self._open = True

    def _close_section(self) -> None:
        if self._open:
            self._append("</section>")
            self._open = False

    def add_key_values(self, rows: list[tuple[str, str]]) -> None:
        body = "".join(f"<tr><th>{_esc(k)}</th><td>{_esc(v)}</td></tr>" for k, v in rows)
        self._append(f'<table class="kv">{body}</table>')

    def add_kpis(self, tiles: list[tuple[str, str]]) -> None:
        """Add a grid of (caption, value) tiles."""
        body = "".join(
            f'<div class="kpi"><b>{_esc(value)}</b><span>{_esc(caption)}</span></div>' for caption, value in tiles
        )
        self._append(f'<div class="kpis">{body}</div>')

    def add_notice(self, title: str, paragraphs: list[str]) -> None:
        """Add a highlighted warning box (outside the cards when added before the first section)."""
        self._close_section()
        body = "".join(f"<p>{_esc(p)}</p>" for p in paragraphs)
        self._append(f'<div class="notice"><b>{_esc(title)}</b>{body}</div>')

    def add_progress(self, rows: list[tuple[str, int, int, str]]) -> None:
        parts = []
        for name, done, total, detail in rows:
            pct = 100.0 * done / total if total > 0 else 0.0
            pct = min(max(pct, 0.0), 100.0)
            if total > 0 and done >= total:
                state = "ok"
            elif done > 0:
                state = "partial"
            else:
                state = "none"
            parts.append(
                '<div class="progress">'
                f'<div class="pname">{_esc(name)}</div>'
                f'<div class="bar"><div class="{state}" style="width: {pct:.1f}%"></div></div>'
                f'<div class="pdetail">{_esc(detail)}</div>'
                "</div>"
            )
        self._append("".join(parts))

    def add_svg(self, caption: str, svg: bytes) -> None:
        data = base64.b64encode(svg).decode("ascii")
        self._append(
            f'<figure><img alt="{_esc(caption)}" src="data:image/svg+xml;base64,{data}">'
            f"<figcaption>{_esc(caption)}</figcaption></figure>"
        )

    def add_checks(self, results: list[CheckResult], labels: dict[str, str], max_items: int = 50) -> None:
        head = "".join(f"<th>{_esc(labels[k])}</th>" for k in ("check", "level", "status", "items"))
        rows = []
        for result in results:
            definition = result.definition
            shown = result.items[:max_items]
            items_html = "".join(f"<li>{_esc(item.label)}</li>" for item in shown)
            hidden = len(result.items) - len(shown)
            if hidden > 0:
                items_html += f'<li class="more">{_esc(labels["more"].format(hidden))}</li>'
            items_cell = f"<ul>{items_html}</ul>" if items_html else ""
            count = f" ({len(result.items)})" if result.status == "fail" else ""
            rows.append(
                f'<tr class="status-{_esc(result.status)} sev-{_esc(definition.severity)}">'
                f"<td>{_esc(definition.title)}"
                f'<span class="sev">{_esc(labels[definition.severity])}</span>'
                f'<span class="ref">{_esc(definition.check_id)} · {_esc(definition.reference)}</span></td>'
                f'<td class="level">{_esc(definition.level)}</td>'
                f'<td class="status">{_esc(labels[result.status])}{_esc(count)}</td>'
                f"<td>{items_cell}</td></tr>"
            )
        self._append(f'<table class="checks"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>')

    def build(self) -> str:
        self._close_section()
        body = "\n".join(self._parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{_esc(self._title)}</title>\n<style>{REPORT_CSS}</style>\n</head>\n<body>\n<main>\n"
            f'<header class="report"><h1>{_esc(self._title)}</h1><p>{_esc(self._subtitle)}</p></header>\n'
            f"{body}\n</main>\n</body>\n</html>\n"
        )
