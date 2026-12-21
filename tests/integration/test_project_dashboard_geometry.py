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

"""Integration tests for the geometric checks of the project dashboard (QGIS, no project)."""

import pytest
from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer, QgsVectorLayerFeatureSource

from mzs_tools.gui.project_dashboard.geometry_checks import (
    GeometryChecksTask,
    find_invalid,
    find_outside,
    find_outside_coverage,
    find_overlaps,
    find_zones_without_sms,
)
from mzs_tools.gui.project_dashboard.stats_model import CheckDef


def square(x0: float, y0: float, x1: float, y1: float) -> QgsGeometry:
    return QgsGeometry.fromWkt(f"POLYGON(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))")


def point(x: float, y: float) -> QgsGeometry:
    return QgsGeometry.fromWkt(f"POINT({x} {y})")


def test_find_overlaps_same_layer_reports_each_pair_once():
    features = [(1, square(0, 0, 10, 10)), (2, square(9, 9, 20, 20))]
    result = find_overlaps(features)
    assert len(result) == 1
    pk_a, pk_b, area = result[0]
    assert (pk_a, pk_b) == (1, 2)
    assert area == pytest.approx(1.0)


def test_find_overlaps_between_layers_uses_both_directions_of_pairing():
    stab = [(5, square(0, 0, 10, 10))]
    instab = [(1, square(9, 9, 20, 20)), (2, square(50, 50, 60, 60))]
    result = find_overlaps(stab, instab)
    assert [(a, b) for a, b, _ in result] == [(5, 1)]


def test_find_overlaps_ignores_edge_touching_and_below_tolerance():
    assert find_overlaps([(1, square(0, 0, 10, 10)), (2, square(10, 0, 20, 10))]) == []
    # 0.001 m² overlap is below the default tolerance of 0.01 m²
    assert find_overlaps([(1, square(0, 0, 10, 10)), (2, square(9.999, 9.999, 20, 20))]) == []


def test_find_overlaps_skips_invalid_geometries():
    bowtie = QgsGeometry.fromWkt("POLYGON((0 0, 10 10, 10 0, 0 10, 0 0))")
    assert find_overlaps([(1, bowtie), (2, square(0, 0, 10, 10))]) == []


def test_find_overlaps_stops_when_canceled():
    features = [(1, square(0, 0, 10, 10)), (2, square(9, 9, 20, 20))]
    assert find_overlaps(features, is_canceled=lambda: True) == []


def test_find_functions_stop_when_canceled():
    bowtie = QgsGeometry.fromWkt("POLYGON((0 0, 10 10, 10 0, 0 10, 0 0))")
    assert find_invalid([(1, bowtie)]) == [(1, "invalid")]
    assert find_invalid([(1, bowtie)], is_canceled=lambda: True) == []

    assert find_outside([(1, point(20, 20))], square(0, 0, 10, 10)) == [1]
    assert find_outside([(1, point(20, 20))], square(0, 0, 10, 10), is_canceled=lambda: True) == []

    zones = [(11, 2002, square(20, 0, 30, 10))]
    assert find_zones_without_sms(zones, []) == [(2002, 11)]
    assert find_zones_without_sms(zones, [], is_canceled=lambda: True) == []

    features = [(1, square(5, 0, 15, 10))]
    assert len(find_outside_coverage(features, square(0, 0, 10, 10))) == 1
    assert find_outside_coverage(features, square(0, 0, 10, 10), is_canceled=lambda: True) == []


def test_find_invalid_reports_bowtie_and_empty_geometries():
    bowtie = QgsGeometry.fromWkt("POLYGON((0 0, 10 10, 10 0, 0 10, 0 0))")
    features = [(1, square(0, 0, 10, 10)), (2, bowtie), (3, QgsGeometry.fromWkt("POLYGON EMPTY")), (4, QgsGeometry())]
    assert find_invalid(features) == [(2, "invalid"), (3, "empty"), (4, "empty")]


def test_find_outside_returns_pkuids_of_features_outside_area():
    area = square(0, 0, 10, 10)
    features = [(1, point(5, 5)), (2, point(20, 20)), (3, QgsGeometry()), (4, square(8, 8, 15, 15))]
    assert find_outside(features, area) == [2, 3]


def test_find_zones_without_sms_reports_unsatisfied_codes_only():
    zones = [
        (10, 2001, square(0, 0, 10, 10)),
        (11, 2002, square(20, 0, 30, 10)),
        (12, 2002, square(40, 0, 50, 10)),
        (13, 1011, square(60, 0, 70, 10)),
        (14, None, square(80, 0, 90, 10)),
    ]
    sms_points = [point(5, 5)]
    # 2002 has no SMS point (smallest pkuid reported); stable and unknown codes are out of range
    assert find_zones_without_sms(zones, sms_points) == [(2002, 11)]


def test_find_zones_without_sms_satisfied_by_any_polygon_of_the_code():
    zones = [(11, 2002, square(20, 0, 30, 10)), (12, 2002, square(40, 0, 50, 10))]
    assert find_zones_without_sms(zones, [point(45, 5)]) == []


def test_find_outside_coverage_reports_area_sticking_out():
    coverage = square(0, 0, 10, 10)
    features = [(1, square(5, 0, 15, 10)), (2, square(1, 1, 9, 9))]
    result = find_outside_coverage(features, coverage)
    assert [pk for pk, _ in result] == [1]
    assert result[0][1] == pytest.approx(50.0)


def test_find_outside_coverage_ignores_differences_below_tolerance():
    assert find_outside_coverage([(1, square(0, 0, 10, 10.05))], square(0, 0, 10, 10)) == []


def memory_layer(name: str, geometry_type: str, extra_fields: str, rows: list[tuple]) -> QgsVectorLayer:
    """Memory layer with a pkuid field; rows are (pkuid, geometry, *extra attribute values)."""
    layer = QgsVectorLayer(f"{geometry_type}?crs=EPSG:32633&field=pkuid:integer{extra_fields}", name, "memory")
    assert layer.isValid()
    features = []
    for pkuid, geom, *attrs in rows:
        feat = QgsFeature(layer.fields())
        feat.setAttributes([pkuid, *attrs])
        feat.setGeometry(geom)
        features.append(feat)
    layer.dataProvider().addFeatures(features)
    return layer


def make_definition(check_id: str) -> CheckDef:
    return CheckDef(check_id, "geometry", "error", "all", check_id, check_id, "test", True)


def test_geometry_checks_task_run_on_memory_layers():
    stab_l1 = memory_layer(
        "stab_l1",
        "Polygon",
        "&field=Tipo_z:integer",
        [(1, square(0, 0, 10, 10), 2001), (2, square(9, 9, 20, 20), 2002), (3, square(100, 100, 110, 110), 2003)],
    )
    sito_puntuale = memory_layer(
        "sito_puntuale",
        "Point",
        "&field=id_spu:string",
        [(1, point(5, 5), "SITE_SMS"), (2, point(500, 500), "SITE_OTHER")],
    )
    sources = {
        "stab_l1": (QgsVectorLayerFeatureSource(stab_l1), None),
        "sito_puntuale": (QgsVectorLayerFeatureSource(sito_puntuale), "id_spu"),
    }
    definitions = {
        check_id: make_definition(check_id)
        for check_id in (
            "GEO_INVALID",
            "GEO_OVERLAP_SELF",
            "GEO_OVERLAP_STAB_INSTAB",
            "GEO_SITES_OUTSIDE",
            "GEO_SMS_ZONES",
            "GEO_L23_OUTSIDE_L1",
        )
    }

    task = GeometryChecksTask(sources, {"SITE_SMS"}, definitions)
    assert task.run()
    assert task.exception is None

    results = {r.definition.check_id: r for r in task.results}
    assert list(results) == list(definitions)

    # most layers are missing: nothing to report, but not everything could be evaluated
    assert results["GEO_INVALID"].status == "not_run"

    overlap = results["GEO_OVERLAP_SELF"]
    assert overlap.status == "fail"
    assert [(i.table, i.pkuid) for i in overlap.items if i.table] == [("stab_l1", 1)]
    assert overlap.items[0].label.startswith("stab_l1 #1 ↔ #2")
    assert all(i.label.startswith("Layer not found:") for i in overlap.items if not i.table)

    assert results["GEO_OVERLAP_STAB_INSTAB"].status == "not_run"

    outside = results["GEO_SITES_OUTSIDE"]
    assert outside.status == "not_run"
    assert "comune_progetto" in outside.items[0].label

    # zone 2001 contains the SMS point; 2002 and 2003 do not
    sms = results["GEO_SMS_ZONES"]
    assert sms.status == "fail"
    assert [(i.table, i.pkuid) for i in sms.items] == [("stab_l1", 2), ("stab_l1", 3)]

    # instab_l1 is missing: the level 1 coverage would be incomplete
    assert results["GEO_L23_OUTSIDE_L1"].status == "not_run"


def test_geometry_checks_task_flags_sites_outside_comune():
    comune = memory_layer("comune_progetto", "Polygon", "", [(1, square(0, 0, 100, 100))])
    sito_puntuale = memory_layer(
        "sito_puntuale", "Point", "&field=id_spu:string", [(1, point(5, 5), "IN"), (2, point(500, 500), "OUT")]
    )
    sources = {
        "comune_progetto": (QgsVectorLayerFeatureSource(comune), None),
        "sito_puntuale": (QgsVectorLayerFeatureSource(sito_puntuale), "id_spu"),
    }
    definitions = {
        check_id: make_definition(check_id)
        for check_id in (
            "GEO_INVALID",
            "GEO_OVERLAP_SELF",
            "GEO_OVERLAP_STAB_INSTAB",
            "GEO_SITES_OUTSIDE",
            "GEO_SMS_ZONES",
            "GEO_L23_OUTSIDE_L1",
        )
    }

    task = GeometryChecksTask(sources, set(), definitions)
    assert task.run()
    results = {r.definition.check_id: r for r in task.results}

    outside = results["GEO_SITES_OUTSIDE"]
    assert outside.status == "fail"
    assert [(i.label, i.table, i.pkuid) for i in outside.items if i.table] == [("OUT", "sito_puntuale", 2)]
    assert "Layer not found: sito_lineare" in [i.label for i in outside.items]
    # stab_l1 is missing: SMS check cannot run, and neither can the level 1 coverage check
    assert results["GEO_SMS_ZONES"].status == "not_run"
    assert results["GEO_L23_OUTSIDE_L1"].status == "not_run"


def test_bar_chart_to_svg():
    from mzs_tools.gui.project_dashboard.charts import BarChart, BarRow

    chart = BarChart()
    chart.set_data([BarRow("GF", 6, "6"), BarRow("GS", 5, "5")])
    svg = chart.to_svg()
    assert svg.startswith(b"<?xml")
    assert b"<svg" in svg
