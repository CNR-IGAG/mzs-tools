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

import pytest

from mzs_tools.gui.project_dashboard.checks import ProjectChecker, get_check_definitions
from mzs_tools.gui.project_dashboard.html_report import HtmlReportBuilder
from mzs_tools.gui.project_dashboard.stats_model import (
    CheckDef,
    CheckItem,
    CheckResult,
    ProjectStats,
    ZoneArea,
    category_areas,
    compliance_score,
    compute_deliverables,
    histogram_bins,
    instab_family,
    severity_counts,
    top_n,
    year_histogram,
    zone_category,
)

pytestmark = pytest.mark.unit


def _result(check_id, status, severity="error", category="zones", items=None):
    definition = CheckDef(check_id, category, severity, "all", check_id, "desc", "ref")
    return CheckResult(definition, status, items or [])


def test_every_sql_check_has_a_method():
    for definition in get_check_definitions().values():
        if not definition.geometric:
            assert callable(getattr(ProjectChecker, f"_check_{definition.check_id.lower()}", None)), (
                definition.check_id
            )


def test_instab_family():
    assert instab_family(30412006) == "FR"
    assert instab_family(3075) == "FAC"
    assert instab_family(30502003) == "LQ"
    assert instab_family(9999) == "unknown"
    assert instab_family(None) == "unknown"


def test_zone_category():
    assert zone_category("stab_l1", 1011) == "stable"
    assert zone_category("stab_l23", 2099) == "amplification"
    assert zone_category("stab_l1", 5) == "unknown"
    assert zone_category("instab_l1", 30412006) == "FR"


def test_category_areas_sums_in_order_and_drops_empty():
    zones = [
        ZoneArea("instab_l1", 3012, 1, 5.0),
        ZoneArea("stab_l1", 2002, 2, 10.0),
        ZoneArea("stab_l1", 2003, 1, 2.5),
        ZoneArea("stab_l1", 1011, 1, 0.0),
    ]
    assert category_areas(zones) == [("amplification", 12.5), ("FR", 5.0)]


def test_year_histogram():
    dates = ["2015-03-01 00:00:00", None, "1900-01-01 00:00:00", "2017-06-14"]
    assert year_histogram(dates) == [("2015", 1), ("2016", 0), ("2017", 1), ("n.d.", 2)]
    assert year_histogram([]) == []
    assert year_histogram([None]) == [("n.d.", 1)]


def test_histogram_bins():
    bins = histogram_bins([0.9, 1.0, 1.05, 1.15, 3.0])
    counts = dict(bins)
    assert len(bins) == 17
    assert counts["<1.0"] == 1
    assert counts["1.0"] == 2
    assert counts["1.1"] == 1
    assert counts["≥2.5"] == 1
    assert histogram_bins([]) == []


def test_compliance_score_weights():
    results = [_result("A", "pass", "error"), _result("B", "fail", "warning")]
    assert compliance_score(results) == 75


def test_compliance_score_none_without_scored_results():
    assert compliance_score([_result("A", "fail", "info"), _result("B", "pass", "info")]) is None
    assert compliance_score([_result("A", "not_run", "error"), _result("B", "not_run", "warning")]) is None
    assert compliance_score([]) is None


def test_severity_counts_counts_failures_only():
    results = [_result("A", "fail", "error"), _result("B", "pass", "error"), _result("C", "fail", "info")]
    assert severity_counts(results) == {"error": 1, "warning": 0, "info": 1}


def test_deliverables_drop_not_run_criteria():
    stats = ProjectStats(table_counts={"stab_l1": 3})
    base = [
        _result("MS_TIPO_Z", "pass"),
        _result("MS_TIPO_I", "pass"),
        _result("GEO_OVERLAP_SELF", "pass"),
    ]
    with_not_run = {d.key: d for d in compute_deliverables(stats, [*base, _result("GEO_SMS_ZONES", "not_run")])}
    assert (with_not_run["mops"].done, with_not_run["mops"].total) == (4, 4)
    with_fail = {d.key: d for d in compute_deliverables(stats, [*base, _result("GEO_SMS_ZONES", "fail")])}
    assert (with_fail["mops"].done, with_fail["mops"].total) == (4, 5)
    assert ("GEO_SMS_ZONES", "missing") in with_fail["mops"].criteria
    assert ("GEO_SMS_ZONES", "not_run") in with_not_run["mops"].criteria


def test_deliverables_criteria_explain_missing_data():
    stats = ProjectStats(table_counts={"geotec": 2})
    cgt = {d.key: d for d in compute_deliverables(stats, [_result("CGT_CODES", "fail")])}["cgt"]
    assert cgt.criteria == (
        ("geotec", "done"),
        ("cgt_elements", "missing"),
        ("geoidr", "missing"),
        ("CGT_CODES", "missing"),
    )
    assert (cgt.done, cgt.total) == (1, 4)


def test_deliverables_plots_total():
    stats = ProjectStats(table_counts={"stab_l23": 5}, plot_pdfs=10)
    plots = {d.key: d for d in compute_deliverables(stats, [])}["plots"]
    assert (plots.done, plots.total) == (4, 4)
    plots = {d.key: d for d in compute_deliverables(ProjectStats(plot_pdfs=1), [])}["plots"]
    assert (plots.done, plots.total) == (1, 3)


def test_top_n_aggregates_remainder():
    rows = [("a", "A", 5), ("b", "B", 4), ("c", "C", 3), ("d", "D", 2)]
    assert top_n(rows, 2, "Other") == [("a", "A", 5), ("b", "B", 4), ("", "Other", 5)]
    assert top_n(rows, 4, "Other") == rows


def test_report_builder_document_and_escaping():
    builder = HtmlReportBuilder("<script>alert(1)</script>", "sub")
    builder.add_section("<b>Section</b>")
    html_text = builder.build()
    assert html_text.startswith("<!DOCTYPE html>")
    assert '<meta charset="utf-8">' in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "<script>" not in html_text
    assert "&lt;b&gt;Section&lt;/b&gt;" in html_text


def test_report_builder_svg_embedded_as_data_uri():
    builder = HtmlReportBuilder("T", "S")
    builder.add_svg("Chart", b"<svg/>")
    assert "data:image/svg+xml;base64,PHN2Zy8+" in builder.build()


def test_report_builder_progress_states():
    builder = HtmlReportBuilder("T", "S")
    builder.add_progress([("a", 2, 4, "2/4"), ("b", 3, 3, "3/3"), ("c", 0, 0, "-"), ("d", 0, 5, "0/5")])
    html_text = builder.build()
    assert 'class="partial" style="width: 50.0%"' in html_text
    assert 'class="ok" style="width: 100.0%"' in html_text
    assert 'class="none" style="width: 0.0%"' in html_text


def test_report_builder_checks_truncates_items():
    labels = {
        "check": "Check",
        "level": "Level",
        "status": "Status",
        "items": "Items",
        "pass": "Pass",
        "fail": "Fail",
        "not_run": "Not run",
        "error": "Error",
        "warning": "Warning",
        "info": "Info",
        "more": "and {} more",
    }
    items = [CheckItem(f"item-{i}") for i in range(7)]
    builder = HtmlReportBuilder("T", "S")
    builder.add_checks(
        [_result("X", "fail", "error", items=items), _result("Y", "pass", "warning")], labels, max_items=3
    )
    html_text = builder.build()
    assert html_text.count("<li>item-") == 3
    assert "item-2" in html_text
    assert "item-3" not in html_text
    assert "and 4 more" in html_text
    assert 'class="status-fail sev-error"' in html_text
    assert 'class="status-pass sev-warning"' in html_text


def test_html_report_kpis_and_notice():
    builder = HtmlReportBuilder("T", "S")
    builder.add_notice("<Experimental>", ["Feedback & bugs"])
    builder.add_section("Key figures")
    builder.add_kpis([("Point sites", "8")])
    html_text = builder.build()
    assert '<div class="kpi"><b>8</b><span>Point sites</span></div>' in html_text
    assert '<div class="notice"><b>&lt;Experimental&gt;</b><p>Feedback &amp; bugs</p></div>' in html_text
    # the notice stays outside the cards
    assert html_text.index('class="notice"') < html_text.index('class="card"')
