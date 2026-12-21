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

"""Integration tests for the MS3 planning model (synthetic geometries, no database)."""

import pytest
from qgis.core import QgsCoordinateReferenceSystem, QgsFeedback, QgsGeometry, QgsPointXY

from mzs_tools.core.ms3_planning.model import (
    CompleteSurvey,
    ControlPoint,
    PlanningCanceled,
    PlanningContext,
    PlanningError,
    PlanningInput,
    PlanningParams,
    Survey,
    Zone,
    associate,
    complete_surveys,
    control_points,
    params_from_dict,
    parse_quality,
    parse_types,
    search_radius,
    summarize,
    union_area,
)

CRS = QgsCoordinateReferenceSystem("EPSG:32633")


def square(x0, y0, x1, y1) -> QgsGeometry:
    return QgsGeometry.fromWkt(f"POLYGON(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))")


def pt(x, y) -> QgsGeometry:
    return QgsGeometry.fromPointXY(QgsPointXY(x, y))


def survey(sid, x, y, stype="S", quality: int | None = 1, family="P") -> Survey:
    return Survey(sid, f"site_{sid}", stype, family, pt(x, y), quality)


def complete(sid, x, y, stype="S", quality: int | None = 1, tipo_z=None, tipo_i=None, zone="STAB") -> CompleteSurvey:
    return CompleteSurvey(survey(sid, x, y, stype, quality), quality, tipo_z, tipo_i, zone)


def centres(points):
    return sorted((p.geom.asPoint().x(), p.geom.asPoint().y()) for p in points)


@pytest.fixture
def ctx():
    return PlanningContext()


AREA = square(0, 0, 2000, 2000)
WHOLE_ZONE = [Zone("A", square(-100, -100, 2100, 2100))]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def test_search_radius():
    assert search_radius(1000, True, 1.05) == pytest.approx(742.46, abs=0.01)
    assert search_radius(500, False, 1.0) == 250


def test_parse_types_and_quality():
    assert parse_types("s, ss;DH  s") == ("S", "SS", "DH")
    assert parse_types(None) == ()
    assert [parse_quality(v) for v in ("1", "1.0", "1,0", " 3 ", "0", "4", "x", "", None)] == [
        1,
        1,
        1,
        3,
        None,
        None,
        None,
        None,
        None,
    ]


def test_params_from_dict_ignores_unknown_and_tuples_lists():
    params = params_from_dict({"cell1": 800.0, "types_pc1": ["S", "DH"], "bogus": 1})
    assert params.cell1 == 800.0
    assert params.types_pc1 == ("S", "DH")
    assert params.cell2 == PlanningParams().cell2


def test_union_area_requires_a_polygon():
    with pytest.raises(PlanningError):
        union_area([pt(0, 0), QgsGeometry()], None)
    u = union_area([square(0, 0, 10, 10), square(5, 0, 20, 10)], None)
    assert u.area() == pytest.approx(200.0)


# ---------------------------------------------------------------------------
# module 1
# ---------------------------------------------------------------------------


def test_complete_surveys_quality_and_zone(ctx):
    data = PlanningInput(
        crs=CRS,
        point_surveys=[
            survey("a", 10, 10, quality=3),
            survey("b", 20, 20, quality=None),
            survey("c", 30, 30, quality=1),
            survey("d", 900, 900, quality=1),
        ],
        stab_zones=[Zone("Z", square(0, 0, 100, 100))],
        instab_zones=[Zone("I", square(25, 25, 35, 35))],
    )
    points, lines = complete_surveys(data, PlanningParams(missing_quality=2), ctx)

    assert lines == []
    qualities = {cs.survey.survey_id: cs.quality for cs in points}
    assert qualities == {"a": 3, "b": 2, "c": 1, "d": 1}
    by_id = {cs.survey.survey_id: cs for cs in points}
    assert by_id["a"].quality_label == "Bassa"
    assert by_id["c"].zone == "INSTAB"
    assert (by_id["c"].tipo_z, by_id["c"].tipo_i) == (None, "I")
    assert (by_id["a"].zone, by_id["a"].tipo_z, by_id["a"].tipo_i) == ("STAB", "Z", None)
    assert (by_id["d"].zone, by_id["d"].tipo_z) == ("ND", None)


def test_complete_surveys_missing_quality_none_is_excluded(ctx):
    data = PlanningInput(crs=CRS, point_surveys=[survey("a", 1, 1, quality=None)])
    points, _ = complete_surveys(data, PlanningParams(missing_quality=None), ctx)
    assert points[0].quality is None
    assert points[0].quality_label == "ND"


# ---------------------------------------------------------------------------
# module 2
# ---------------------------------------------------------------------------


def test_grid_centres_and_attributes(ctx):
    pc1, pc2, clipped_stab, _ = control_points(AREA, WHOLE_ZONE, [], PlanningParams(), CRS, ctx)

    assert len(pc1) == 4
    assert centres(pc1) == [(500, 500), (500, 1500), (1500, 500), (1500, 1500)]
    assert len(pc2) == 16
    assert all(p.pc_type in ("1", "2") and p.tipo_z == "A" and p.zone_flag == "stab" for p in pc1 + pc2)
    assert clipped_stab[0].geom.area() == pytest.approx(2000 * 2000)


def test_type3_point_for_uncovered_stab_polygon(ctx):
    stab = [Zone("A", square(-100, -100, 2100, 2100)), Zone("B", square(100, 100, 200, 200))]
    pc1, _, _, _ = control_points(AREA, stab, [], PlanningParams(), CRS, ctx)

    type3 = [p for p in pc1 if p.pc_type == "3"]
    assert len(type3) == 1
    assert type3[0].tipo_z == "B"
    assert square(100, 100, 200, 200).contains(type3[0].geom)
    assert len(pc1) == 5


def test_no_type3_when_disabled(ctx):
    stab = [Zone("B", square(100, 100, 200, 200))]
    pc1, _, _, _ = control_points(AREA, stab, [], PlanningParams(add_type3=False), CRS, ctx)
    assert all(p.pc_type != "3" for p in pc1)


@pytest.mark.parametrize("pc_in_instab", [False, True])
def test_instab_centres(ctx, pc_in_instab):
    instab = [Zone("I", square(400, 400, 600, 600))]  # contains the centre (500, 500)
    pc1, _, _, clipped_instab = control_points(
        AREA, WHOLE_ZONE, instab, PlanningParams(pc_in_instab=pc_in_instab), CRS, ctx
    )

    assert len(clipped_instab) == 1
    grid = [p for p in pc1 if p.pc_type == "1"]
    if pc_in_instab:
        assert len(grid) == 4
        inside = next(p for p in grid if p.geom.asPoint().x() == 500 and p.geom.asPoint().y() == 1500)
        assert inside.tipo_i is None and inside.tipo_z == "A"
        instab_pc = next(p for p in grid if p.tipo_i == "I")
        assert instab_pc.tipo_z is None
        assert instab_pc.zone_flag == "instab"
        assert (instab_pc.geom.asPoint().x(), instab_pc.geom.asPoint().y()) == (500, 500)
    else:
        assert len(grid) == 3
        assert (500, 500) not in centres(grid)
        assert all(p.tipo_i is None for p in pc1)


def test_grid_is_limited(ctx):
    area = square(0, 0, 9000, 8000)
    with pytest.raises(PlanningError):
        control_points(area, [], [], PlanningParams(cell1=1), CRS, ctx)


def test_geographic_crs_is_rejected(ctx):
    with pytest.raises(PlanningError):
        control_points(AREA, [], [], PlanningParams(), QgsCoordinateReferenceSystem("EPSG:4326"), ctx)


def test_cancel_raises():
    feedback = QgsFeedback()
    feedback.cancel()
    with pytest.raises(PlanningCanceled):
        control_points(AREA, [], [], PlanningParams(), CRS, PlanningContext(feedback))


# ---------------------------------------------------------------------------
# module 3
# ---------------------------------------------------------------------------

RADIUS = 100.0
PC_A = ControlPoint(pt(0, 0), "1", "A", None)


def assoc_ids(surveys, params=None, point=PC_A, types=("S",)):
    result = associate([point], surveys, types, RADIUS, params or PlanningParams(), PlanningContext())
    return result[0]


def test_association_zone_coherence():
    ap = assoc_ids([complete("a", 50, 0, tipo_z="A"), complete("b", 60, 0, tipo_z="B")])
    assert ap.survey_ids == ("a",)
    assert ap.counts == {"S": 1}
    assert ap.total == 1


def test_association_radius():
    ap = assoc_ids([complete("in", 99, 0, tipo_z="A"), complete("out", 101, 0, tipo_z="A")])
    assert ap.survey_ids == ("in",)


@pytest.mark.parametrize("min_quality, expected", [(1, ()), (2, ("a",))])
def test_association_quality_filter(min_quality, expected):
    ap = assoc_ids([complete("a", 10, 0, quality=2, tipo_z="A")], PlanningParams(min_quality=min_quality))
    assert ap.survey_ids == expected


def test_association_quality_none_is_always_excluded():
    surveys = [complete("a", 10, 0, quality=None, tipo_z="A")]
    assert assoc_ids(surveys, PlanningParams(filter_quality=False)).survey_ids == ()


def test_association_quality_is_the_worst():
    ap = assoc_ids(
        [complete("a", 10, 0, quality=1, tipo_z="A"), complete("b", 20, 0, quality=2, tipo_z="A")],
        PlanningParams(min_quality=3),
    )
    assert ap.quality == 2
    assert ap.quality_label == "Media"


@pytest.mark.parametrize("surveys_in_instab, expected", [(False, ()), (True, ("a",))])
def test_association_instab_surveys(surveys_in_instab, expected):
    point = ControlPoint(pt(0, 0), "1", None, "I")
    ap = assoc_ids(
        [complete("a", 10, 0, tipo_i="I", zone="INSTAB")],
        PlanningParams(surveys_in_instab=surveys_in_instab),
        point=point,
    )
    assert ap.survey_ids == expected


def test_association_unclassified_point_has_no_constraint():
    point = ControlPoint(pt(0, 0), "1", None, None)
    ap = assoc_ids([complete("a", 10, 0, zone="ND")], point=point)
    assert ap.survey_ids == ("a",)


def test_association_deduplicates_ids_and_counts_all_types():
    ap = assoc_ids(
        [
            complete("a", 10, 0, tipo_z="A"),
            complete("a", 20, 0, tipo_z="A"),
            complete("m", 30, 0, stype="MASW", tipo_z="A"),
            complete("x", 40, 0, stype="DH", tipo_z="A"),
        ],
        types=("S", "MASW", "HVSR"),
    )
    assert ap.survey_ids == ("a", "m")
    assert ap.counts == {"S": 1, "MASW": 1, "HVSR": 0}


# ---------------------------------------------------------------------------
# module 4
# ---------------------------------------------------------------------------


def run_summary(assoc1, surveys, params, stab=None, ctx=None):
    return summarize(assoc1, [], surveys, stab or [], [], AREA, params, ctx or PlanningContext())


def test_survey_counted_once_per_zone():
    surveys = [complete("a", 10, 0, tipo_z="A")]
    points = [ControlPoint(pt(0, 0), "1", "A", None), ControlPoint(pt(50, 0), "1", "A", None)]
    assoc = associate(points, surveys, ("S",), RADIUS, PlanningParams(), PlanningContext())
    stab = [Zone("A", square(0, 0, 100, 100)), Zone("B", square(500, 500, 600, 600))]

    types, style_field, mops, instab, zones_stab, zones_instab = run_summary(
        assoc, surveys, PlanningParams(types_pc1=("S",), types_pc2=()), stab
    )

    assert types == ["S"]
    assert style_field == "nS"
    assert [r.value for r in mops] == ["A"]
    assert mops[0].total == 1
    assert mops[0].survey_ids == ("a",)
    assert instab == [] and zones_instab == []
    assert [z.value for z in zones_stab] == ["A", "B"]
    assert [z.total for z in zones_stab] == [1, 0]
    assert zones_stab[1].survey_ids == ()
    assert zones_stab[0].geom.isMultipart()


@pytest.mark.parametrize("reference, expected", [("TOT", "nTOT"), ("XX", "nDH"), ("hvsr", "nHVSR")])
def test_style_field(reference, expected):
    ctx = PlanningContext()
    params = PlanningParams(types_pc1=("DH", "S"), types_pc2=("HVSR",), reference_type=reference)
    _, style_field, *_ = run_summary([], [], params, ctx=ctx)

    assert style_field == expected
    assert any(level == 1 for level, _ in ctx.messages) == (reference == "XX")


def test_summary_requires_types():
    with pytest.raises(PlanningError):
        run_summary([], [], PlanningParams(types_pc1=(), types_pc2=()))
