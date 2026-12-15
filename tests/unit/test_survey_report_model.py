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

from mzs_tools.core.survey_report.model import (
    LithologySequence,
    Note,
    ParamRow,
    ReportInput,
    StratColumn,
    Survey,
    ZoneParam,
    find_identical_columns,
    layer_stats,
    ntc_category,
    prepare,
    sms_per_zone,
    vs_eq,
)

# -----------------------------------------------------------------------------
# NTC 2018 subsoil category and Vs,eq
# -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("vs", "h_bed", "expected"),
    [
        (850, None, "A"),
        (500, 10, "B"),
        (250, None, "C"),
        (150, None, "D"),
        (250, 9.5, "E"),
        (150, 30, "E"),
        (250, 31, "C"),
        (90, None, None),
    ],
)
def test_ntc_category(vs, h_bed, expected):
    assert ntc_category(vs, h_bed) == expected


def test_vs_eq_with_shallow_bedrock():
    res = vs_eq([(0, 2.5, 155.43), (2.5, 9.5, 311.99), (9.5, 18, 897.44)])
    assert res is not None
    assert res.h == pytest.approx(9.5)
    assert res.h_bed == pytest.approx(9.5)
    assert res.vs_eq == pytest.approx(9.5 / (2.5 / 155.43 + 7 / 311.99))
    assert res.vs_eq == pytest.approx(246.6, abs=0.1)
    assert not res.provisional
    assert ntc_category(res.vs_eq, res.h_bed) == "E"


def test_vs_eq_short_profile_without_bedrock_is_provisional():
    res = vs_eq([(0, 10, 200.0), (10, 20, 300.0)])
    assert res is not None
    assert res.provisional
    assert res.h == pytest.approx(30)
    assert res.h_bed is None
    assert res.data_depth == pytest.approx(20)
    # the last stratum is extended down to 30 m
    assert res.vs_eq == pytest.approx(30 / (10 / 200 + 20 / 300))


# -----------------------------------------------------------------------------
# identical columns
# -----------------------------------------------------------------------------


def _column(survey_id, limits, codes=("SM", "ALS")):
    return StratColumn(
        origin="puntuale",
        site_id="site_" + survey_id,
        survey_id=survey_id,
        zone=None,
        depth=limits[-1],
        codes=tuple(codes),
        limits=tuple(limits),
        n_strata=len(codes),
        sequence=LithologySequence(tuple(codes)),
    )


def test_identical_columns_depend_on_tolerance():
    columns = [_column("S1", (2.0, 5.0)), _column("S2", (2.3, 5.3))]

    rows, n_groups = find_identical_columns(columns, with_zone=False, tolerance=0.5)
    assert n_groups == 1
    assert rows is not None
    assert [(r[0], r[1], r[4]) for r in rows] == [("C1", 2, "S1"), ("C1", 2, "S2")]
    assert rows[0][-2] == 0  # reference column: no difference
    assert rows[1][-2] == pytest.approx(0.3)

    rows, n_groups = find_identical_columns(columns, with_zone=False, tolerance=0.0)
    assert (rows, n_groups) == ([], 0)


def test_identical_columns_require_same_sequence():
    columns = [_column("S1", (2.0, 5.0)), _column("S2", (2.0, 5.0), codes=("SM", "GW"))]
    assert find_identical_columns(columns, with_zone=False, tolerance=5.0) == ([], 0)


def test_identical_columns_without_columns():
    assert find_identical_columns([], with_zone=False) == (None, 0)


# -----------------------------------------------------------------------------
# one SMS per Tipo_z
# -----------------------------------------------------------------------------


def _survey(survey_id, bottom=None, zone=None, polygons=()):
    return Survey(
        origin="puntuale",
        site_id="site_" + survey_id,
        survey_id=survey_id,
        prov=None,
        comune=None,
        address=None,
        x=None,
        y=None,
        elevation=None,
        top=None,
        bottom=bottom,
        date=None,
        notes=None,
        doc=None,
        zone=zone,
        zone_polygons=tuple(polygons),
    )


def test_sms_per_zone_keeps_bedrock_even_if_shallower():
    surveys = [_survey("S1", zone="2005", polygons=(1,)), _survey("S2", zone="2005", polygons=(1,))]
    depths = {("puntuale", "S1"): 40.0, ("puntuale", "S2"): 10.0}
    rows, n_zones, n_excess = sms_per_zone(surveys, {("puntuale", "S2")}, depths)

    by_id = {r.survey_id: r for r in rows}
    assert (n_zones, n_excess) == (1, 1)
    assert by_id["S2"].status == "keep"
    assert by_id["S2"].note == Note("keep_bedrock")
    assert by_id["S1"].status == "excess"
    assert by_id["S1"].note == Note("same_zone_as", ("S2",))


def test_sms_per_zone_same_depth_keeps_first_id():
    surveys = [_survey("S2", zone="2001"), _survey("S1", zone="2001")]
    depths = {("puntuale", "S1"): 20.0, ("puntuale", "S2"): 20.0}
    rows, _, n_excess = sms_per_zone(surveys, set(), depths)

    by_id = {r.survey_id: r for r in rows}
    assert n_excess == 1
    assert by_id["S1"].status == "keep"
    assert by_id["S1"].note == Note("keep_deepest_no_bedrock")
    assert by_id["S2"].status == "excess"


def test_sms_per_zone_deepest_wins_without_bedrock():
    surveys = [_survey("S1", zone="2001"), _survey("S2", zone="2001")]
    depths = {("puntuale", "S1"): 10.0, ("puntuale", "S2"): 25.0}
    rows, _, _ = sms_per_zone(surveys, set(), depths)
    assert {r.survey_id: r.status for r in rows} == {"S2": "keep", "S1": "excess"}


def test_sms_per_zone_special_zones_are_never_in_excess():
    surveys = [
        _survey("S1", zone="n.d."),
        _survey("S2", zone="n.d."),
        _survey("S3", zone="2001, 2002"),
        _survey("S4", zone="2003"),
    ]
    rows, n_zones, n_excess = sms_per_zone(surveys, set(), {})
    assert (n_zones, n_excess) == (0, 0)
    assert {r.survey_id: r.status for r in rows} == {
        "S1": "outside",
        "S2": "outside",
        "S3": "boundary",
        "S4": "unique",
    }


# -----------------------------------------------------------------------------
# statistics per stratum
# -----------------------------------------------------------------------------


def _zp(survey_id, top, bottom, value, param="VS"):
    return ZoneParam("puntuale", "MASW", survey_id, param, top, bottom, value)


def test_layer_stats_weighted_and_harmonic_means():
    # overlap with the stratum [2, 6): 2 m of 200 and 4 m of 400
    recs = [_zp("S1", 0, 4, 200.0), _zp("S2", 2, 8, 400.0)]
    stats = layer_stats(recs, 2.0, 6.0, last=False)
    assert stats is not None
    n, vmin, mean, vmax, harmonic, surveys = stats
    assert n == 2
    assert (vmin, vmax) == (200.0, 400.0)
    assert mean == pytest.approx((200 * 2 + 400 * 4) / 6)
    assert harmonic == pytest.approx(6 / (2 / 200 + 4 / 400))
    assert surveys == [("MASW", "S1"), ("MASW", "S2")]


def test_layer_stats_ignores_intervals_outside_the_stratum():
    assert layer_stats([_zp("S1", 6, 9, 300.0)], 2.0, 6.0, last=False) is None


def test_layer_stats_point_at_bottom_counts_only_for_last_stratum():
    recs = [_zp("S1", 6.0, 6.0, 120.0, param="SPT")]
    assert layer_stats(recs, 2.0, 6.0, last=False) is None
    stats = layer_stats(recs, 2.0, 6.0, last=True)
    assert stats is not None
    assert stats[0] == 1
    assert stats[2] == pytest.approx(120.0)
    # a point at the top of a stratum belongs to it
    assert layer_stats([_zp("S1", 2.0, 2.0, 5.0, param="SPT")], 2.0, 6.0, last=False) is not None


def test_layer_stats_values_without_depth():
    recs = [_zp("S1", None, None, 10.0, param="X"), _zp("S2", 0, 2, 99.0, param="X")]
    stats = layer_stats(recs, None, None, last=False)
    assert stats is not None
    assert stats[0] == 1
    assert stats[2] == pytest.approx(10.0)


# -----------------------------------------------------------------------------
# prepare: consistency checks
# -----------------------------------------------------------------------------


def _param(survey_id, top, bottom, value, param="L"):
    return ParamRow(
        origin="puntuale",
        site_id="site_" + survey_id,
        survey_id=survey_id,
        param=param,
        top=top,
        bottom=bottom,
        thickness=None,
        elev_top=None,
        elev_bot=None,
        value=value,
        support_value=None,
        reliability=None,
        notes=None,
        site_elevation=None,
        survey_bottom=None,
    )


def _prepare_column(strata, survey_bottom=None, labels=None):
    data = ReportInput(
        survey_type="S",
        param_filter=None,
        surveys=[_survey("S1", bottom=survey_bottom)],
        params=[_param("S1", top, bottom, code) for top, bottom, code in strata],
        lithology_labels={"SM": "sand", "ALS": "silty clay"} if labels is None else labels,
    )
    return prepare(data)


def _row_notes(report):
    """Notes of each data row (last column)."""
    return [list(row[-1] or ()) for row in report.data_rows]


def test_prepare_consistent_column_has_no_notes():
    report = _prepare_column([(0, 2, "SM"), (2, 5, "ALS")], survey_bottom=5)
    assert _row_notes(report) == [[], []]
    assert report.n_anomalies == 0
    assert report.summary_rows[0][-1] is None


def test_prepare_gap_between_strata():
    report = _prepare_column([(0, 2, "SM"), (3, 5, "ALS")], survey_bottom=5)
    first, second = _row_notes(report)
    assert first == []
    assert [n.kind for n in second] == ["gap_above"]
    assert second[0].args == (pytest.approx(1.0),)
    assert report.n_anomalies == 1
    assert Note("param_issue", ("L", 2, second[0])) in report.summary_rows[0][-1]


def test_prepare_overlap_between_strata():
    report = _prepare_column([(0, 3, "SM"), (2, 5, "ALS")], survey_bottom=5)
    _, second = _row_notes(report)
    assert [n.kind for n in second] == ["overlap_above"]
    assert second[0].args == (pytest.approx(1.0),)


def test_prepare_first_stratum_not_at_zero():
    report = _prepare_column([(0.5, 2, "SM"), (2, 5, "ALS")], survey_bottom=5)
    first, second = _row_notes(report)
    assert [n.kind for n in first] == ["first_not_at_zero"]
    assert second == []


def test_prepare_unknown_lithology():
    report = _prepare_column([(0, 2, "XX"), (2, 5, "SM")], survey_bottom=5)
    first, second = _row_notes(report)
    assert [n.kind for n in first] == ["unknown_lithology"]
    assert second == []
    assert report.n_anomalies == 1


def test_prepare_bottom_mismatch_with_survey_depth():
    report = _prepare_column([(0, 2, "SM"), (2, 4, "ALS")], survey_bottom=5)
    assert _row_notes(report) == [[], []]
    assert report.summary_rows[0][-1] == (Note("bottom_mismatch", (4.0, 5.0)),)
