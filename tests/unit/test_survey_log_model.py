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

from mzs_tools.gui.survey_dashboard.log_model import (
    GrainSizeSample,
    LithologyStyle,
    LogIssue,
    ProfileSample,
    Stratum,
    SurveyLogData,
    build_grain_size,
    build_markers,
    build_profile,
    check_strata,
    default_profile,
    depth_range,
    group_markers,
    lithology_style,
    nice_tick_step,
    parse_float,
)

KNOWN = {"RI", "SM", "ALS"}


def _kinds(issues):
    return [(i.kind, i.severity) for i in issues]


def test_consistent_column_has_no_issues():
    strata = [Stratum(1, "RI", 0, 2.1), Stratum(2, "SM", 2.1, 4.7), Stratum(3, "ALS", 4.7, 5.0)]
    assert check_strata(strata, None, None, KNOWN, True) == []


def test_overlap():
    issues = check_strata([Stratum(1, "RI", 0, 3), Stratum(2, "SM", 2, 5)], None, None, KNOWN, True)
    assert issues == [LogIssue("overlap", "error", 2, 2)]


def test_gap():
    issues = check_strata([Stratum(1, "RI", 0, 2), Stratum(2, "SM", 3, 5)], None, None, KNOWN, True)
    assert issues == [LogIssue("gap", "warning", 1, 2)]


def test_unknown_lithology():
    issues = check_strata([Stratum(1, "XX", 0, 2)], None, None, KNOWN, True)
    assert _kinds(issues) == [("unknown_lithology", "error")]
    assert issues[0].pkuid == 1


def test_missing_lithology_code_is_unknown():
    issues = check_strata([Stratum(1, None, 0, 2)], None, None, KNOWN, True)
    assert _kinds(issues) == [("unknown_lithology", "error")]


def test_missing_and_inverted_depth_are_excluded_from_ordering():
    strata = [Stratum(1, "RI", 0, 2), Stratum(2, "SM", None, 4), Stratum(3, "SM", 5, 3), Stratum(4, "ALS", 2, 4)]
    issues = check_strata(strata, None, None, KNOWN, True)
    assert _kinds(issues) == [("missing_depth", "error"), ("inverted_depth", "error")]


def test_no_strata():
    assert check_strata([], None, None, KNOWN, True) == [LogIssue("no_strata", "warning")]
    assert check_strata([], None, None, KNOWN, False) == []


def test_top_mismatch():
    issues = check_strata([Stratum(1, "RI", 1, 2)], None, None, KNOWN, True)
    assert issues == [LogIssue("top_mismatch", "warning", 1, 1)]
    assert check_strata([Stratum(1, "RI", 1, 2)], 1.0, None, KNOWN, True) == []


def test_survey_bottom_checks():
    strata = [Stratum(1, "RI", 0, 5)]
    short = check_strata(strata, None, 10, KNOWN, True)
    assert _kinds(short) == [("short_of_bottom", "warning")]
    beyond = check_strata(strata, None, 3, KNOWN, True)
    assert _kinds(beyond) == [("beyond_bottom", "warning")]
    assert check_strata(strata, None, 5.001, KNOWN, True) == []


def test_lithology_style():
    assert lithology_style("SFALS") == LithologyStyle("#0019c4", True, True, None)
    assert lithology_style("ISS").stratified is True
    assert lithology_style("IS").stratified is False
    assert lithology_style("ZZ") is None
    assert lithology_style(None) is None
    assert lithology_style("SF") is None
    assert lithology_style("RI") == LithologyStyle("#ffffff", False, False, "#9e8a7a")
    assert lithology_style("CVT") == LithologyStyle("#ffffff", False, False, None)
    assert lithology_style("SM") == LithologyStyle("#ffe680", False, False, None)
    assert lithology_style("GRS") == LithologyStyle("#52a8ff", False, True, None)


def test_parse_float():
    assert parse_float("12,5") == 12.5
    assert parse_float(" 3.5 ") == 3.5
    assert parse_float(4) == 4.0
    assert parse_float("SM") is None
    assert parse_float("") is None
    assert parse_float(None) is None
    assert parse_float("nan") is None


def test_nice_tick_step():
    assert nice_tick_step(30) == 2
    assert nice_tick_step(5) == 0.5
    assert nice_tick_step(1e9) == 1000


def test_build_profile_drops_non_numeric_rows():
    rows = [
        (1, 5.0, 8.0, "300,5"),
        (2, 0.0, 5.0, "abc"),
        (3, None, 2.0, "10"),
        (4, 0.0, 0.0, "100"),
        (5, 0.0, 5.0, None),
    ]
    assert build_profile(rows) == [ProfileSample(4, 0.0, None, 100.0), ProfileSample(1, 5.0, 8.0, 300.5)]


def test_build_markers_keeps_non_numeric_ids():
    rows = [(1, 23.0, 23.6, " C2 "), (2, 14.0, 14.5, "1"), (3, None, 2.0, "C3"), (4, 5.0, None, None)]
    assert build_markers(rows) == [
        ProfileSample(4, 5.0, None, None, None),
        ProfileSample(2, 14.0, 14.5, None, "1"),
        ProfileSample(1, 23.0, 23.6, None, "C2"),
    ]


def test_group_markers_joins_contiguous_spt_increments():
    spt = build_markers([(1, 12.0, 12.15, "7"), (2, 12.15, 12.3, "13"), (3, 12.3, 12.45, "17"), (4, 15.0, 15.15, "9")])
    assert [[s.label for s in group] for group in group_markers(spt)] == [["7", "13", "17"], ["9"]]
    # point markers are never joined
    points = build_markers([(1, 2.0, None, "A"), (2, 2.0, None, "B")])
    assert len(group_markers(points)) == 2


def test_build_grain_size_groups_fractions_by_sample_interval():
    rows = [
        ("SA", 1, 14.0, 14.5, "40"),
        ("GH", 2, 14.0, 14.5, "5,5"),
        ("W", 3, 14.0, 14.5, "22"),  # not a grain size fraction
        ("AR", 4, 23.2, 23.6, "60"),
        ("LM", 5, 23.2, 23.6, "n.d."),  # not numeric
        ("LM", 6, None, 3.0, "10"),  # no depth
    ]
    assert build_grain_size(rows) == [
        GrainSizeSample(14.0, 14.5, {"SA": 40.0, "GH": 5.5}, (1, 2)),
        GrainSizeSample(23.2, 23.6, {"AR": 60.0}, (4,)),
    ]


def _data(**kwargs):
    base = dict(
        title="t",
        survey_top=None,
        survey_bot=None,
        strata=[],
        lithology_labels={},
        water_depths=[],
        profiles={},
        profile_units={},
        issues=[],
    )
    base.update(kwargs)
    return SurveyLogData(**base)


def test_depth_range():
    assert depth_range(_data()) is None
    assert depth_range(_data(survey_bot=0)) is None
    data = _data(
        strata=[Stratum(1, "RI", 0, 4.0), Stratum(2, "SM", None, None)],
        water_depths=[6.5],
        profiles={"VS": [ProfileSample(1, 0, 18.0, 100.0)]},
        survey_bot=12,
    )
    assert depth_range(data) == (0.0, 18.0)


def test_default_profile():
    assert default_profile(["QC", "VS"]) == "VS"
    assert default_profile(["ZZ", "AA"]) == "AA"
    assert default_profile([]) is None
