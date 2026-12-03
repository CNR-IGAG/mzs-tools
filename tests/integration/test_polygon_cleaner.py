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

"""Integration tests for the polygon topological cleanup engine (QGIS, no project)."""

import itertools
import random
import shutil

import pytest
from qgis.core import QgsFeedback, QgsGeometry, QgsPointXY

from mzs_tools.core.db_manager import DatabaseManager
from mzs_tools.core.polygon_cleaner import (
    COVERAGE_TOOLS_AVAILABLE,
    CleanerCanceled,
    CleanerParams,
    build_edits,
    change_areas,
    clean_polygons,
    format_summary,
    restore_tables_from_backup,
    write_table_edits,
)

STAB = "stab"
INSTAB = "instab"


def square(x0: float, y0: float, x1: float, y1: float) -> QgsGeometry:
    return QgsGeometry.fromWkt(f"POLYGON(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))")


def assert_no_overlaps(geometries, tolerance: float = 1e-6) -> None:
    items = list(geometries)
    for a, b in itertools.combinations(items, 2):
        if a.boundingBox().intersects(b.boundingBox()):
            assert a.intersection(b).area() < tolerance


# ---------------------------------------------------------------------------
# cleaning rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "priority, expected_stab, expected_instab",
    [(STAB, 100.0, 80.0), (INSTAB, 80.0, 100.0)],
)
def test_priority_layer_prevails_on_overlap(priority, expected_stab, expected_instab):
    result = clean_polygons(
        {STAB: [(1, square(0, 0, 10, 10))], INSTAB: [(1, square(8, 0, 18, 10))]},
        CleanerParams(priority_layer=priority),
    )

    assert result.geometries[(STAB, 1)].area() == pytest.approx(expected_stab)
    assert result.geometries[(INSTAB, 1)].area() == pytest.approx(expected_instab)
    assert result.deleted == []
    assert result.stats.overlap_area == pytest.approx(20.0)
    assert result.stats.removed == []
    assert result.stats.gaps_left == 0


def test_duplicate_is_removed_from_the_lower_priority_layer():
    result = clean_polygons(
        {STAB: [(1, square(0, 0, 10, 10))], INSTAB: [(7, square(0, 0, 10, 10))]},
        CleanerParams(priority_layer=STAB),
    )

    assert (INSTAB, 7) in result.deleted
    assert (INSTAB, 7) in result.stats.removed
    assert (INSTAB, 7) not in result.geometries
    assert result.geometries[(STAB, 1)].area() == pytest.approx(100.0)


def test_smaller_polygon_prevails_within_a_layer():
    result = clean_polygons(
        {STAB: [(1, square(0, 0, 10, 10)), (2, square(2, 2, 6, 6))]},
        CleanerParams(),
    )

    assert result.geometries[(STAB, 2)].area() == pytest.approx(16.0)
    assert result.geometries[(STAB, 1)].area() == pytest.approx(84.0)
    assert result.stats.absorbed == 0
    assert result.deleted == []


@pytest.mark.parametrize("delete_isolated", [False, True])
def test_small_polygon_is_absorbed_and_isolated_one_is_kept_or_deleted(delete_isolated):
    stab = [
        (1, square(0, 0, 10, 10)),
        (2, square(20, 0, 20.5, 10)),  # area 5, touches only the Instab
        (3, square(100, 100, 102, 102)),  # area 4, no neighbours
    ]
    instab = [(1, square(10, 0, 20, 10))]

    result = clean_polygons(
        {STAB: stab, INSTAB: instab}, CleanerParams(priority_layer=STAB, delete_isolated=delete_isolated)
    )

    assert (STAB, 2) in result.deleted
    assert (STAB, 2) not in result.geometries
    assert result.geometries[(INSTAB, 1)].area() == pytest.approx(105.0)
    assert result.geometries[(STAB, 1)].area() == pytest.approx(100.0)
    assert result.stats.absorbed == 1
    assert result.stats.isolated == 1
    assert result.stats.isolated_deleted is delete_isolated
    if delete_isolated:
        assert (STAB, 3) in result.deleted
        assert (STAB, 3) not in result.geometries
    else:
        assert (STAB, 3) not in result.deleted
        assert result.geometries[(STAB, 3)].area() == pytest.approx(4.0)


def _gap_case():
    stab = QgsGeometry.fromWkt("POLYGON((0 0, 30 0, 30 30, 0 30, 0 0), (10 10, 10 20, 20 20, 20 10, 10 10))")
    return [(1, stab)], [(1, square(10, 10, 19.8, 20))]


def test_small_gap_is_filled_by_the_neighbour_with_the_longest_border():
    stab, instab = _gap_case()

    result = clean_polygons({STAB: stab, INSTAB: instab}, CleanerParams(priority_layer=STAB))

    assert result.geometries[(STAB, 1)].area() == pytest.approx(802.0)
    assert result.geometries[(INSTAB, 1)].area() == pytest.approx(98.0)
    assert result.stats.gaps_filled == 1
    assert result.stats.gaps_left == 0


def test_gap_above_the_maximum_area_is_left():
    stab, instab = _gap_case()

    result = clean_polygons({STAB: stab, INSTAB: instab}, CleanerParams(priority_layer=STAB, max_gap_area=1))

    assert result.geometries[(STAB, 1)].area() == pytest.approx(800.0)
    assert result.geometries[(INSTAB, 1)].area() == pytest.approx(98.0)
    assert result.stats.gaps_filled == 0
    assert result.stats.gaps_left == 1


def test_null_geometry_is_skipped():
    result = clean_polygons({STAB: [(1, square(0, 0, 10, 10)), (2, QgsGeometry())], INSTAB: []}, CleanerParams())

    assert result.stats.skipped == [(STAB, 2)]
    assert (STAB, 2) not in result.geometries
    assert (STAB, 2) not in result.deleted
    assert (STAB, 1) in result.geometries
    assert result.stats.read == {STAB: 2, INSTAB: 0}


def test_output_is_a_partition_for_random_overlapping_circles():
    random.seed(1)
    stab, instab = [], []
    for i in range(200):
        center = QgsPointXY(random.uniform(0, 100), random.uniform(0, 100))
        circle = QgsGeometry.fromPointXY(center).buffer(random.uniform(4, 10), 8)
        (stab if i % 2 == 0 else instab).append((i, circle))

    result = clean_polygons({STAB: stab, INSTAB: instab}, CleanerParams(priority_layer=STAB))

    assert result.geometries
    assert_no_overlaps(result.geometries.values())
    assert all(g.isGeosValid() for g in result.geometries.values())
    if COVERAGE_TOOLS_AVAILABLE:
        assert result.stats.coverage_valid is True


@pytest.mark.skipif(not COVERAGE_TOOLS_AVAILABLE, reason="coverage simplification not available")
def test_simplification_reduces_vertices_preserving_topology():
    ys = [i * 0.1 for i in range(201)]
    border = [(10 + (0.1 if i % 2 else 0.0), y) for i, y in enumerate(ys)]
    left = [(0, 0)] + border + [(0, 20)]
    right = [(20, 0)] + border + [(20, 20)]
    wkt = lambda pts: "POLYGON((" + ", ".join(f"{x} {y}" for x, y in pts + [pts[0]]) + "))"  # noqa: E731
    stab = [(1, QgsGeometry.fromWkt(wkt(left)))]
    instab = [(1, QgsGeometry.fromWkt(wkt(list(reversed(right)))))]

    layers = {STAB: stab, INSTAB: instab}
    reference = clean_polygons(layers, CleanerParams(priority_layer=STAB))
    result = clean_polygons(layers, CleanerParams(priority_layer=STAB, simplify_tolerance=1.0))

    def vertices(res):
        return sum(g.constGet().nCoordinates() for g in res.geometries.values())

    assert result.stats.simplified is True
    assert vertices(result) < vertices(reference)
    assert_no_overlaps(result.geometries.values())
    assert result.stats.coverage_valid is True


def test_canceled_feedback_raises():
    feedback = QgsFeedback()
    feedback.cancel()

    with pytest.raises(CleanerCanceled):
        clean_polygons({STAB: [(1, square(0, 0, 10, 10))]}, CleanerParams(), feedback)


def test_edits_change_areas_and_summary():
    stab_geom = square(0, 0, 10, 10)
    instab_geom = square(8, 0, 18, 10)
    result = clean_polygons({STAB: [(1, stab_geom)], INSTAB: [(1, instab_geom)]}, CleanerParams(priority_layer=STAB))

    stab_updates, stab_deletes = build_edits({1: stab_geom}, result, STAB)
    instab_updates, instab_deletes = build_edits({1: instab_geom}, result, INSTAB)

    assert stab_updates == {} and stab_deletes == []
    assert list(instab_updates) == [1] and instab_deletes == []
    changes = change_areas({1: instab_geom}, instab_updates, instab_deletes)
    assert [(fid, kind) for fid, kind, _ in changes] == [(1, "removed")]
    assert changes[0][2].area() == pytest.approx(20.0)
    assert [(fid, kind) for fid, kind, _ in change_areas({1: stab_geom}, {}, [1])] == [(1, "deleted")]
    assert "20.00" in format_summary(result.stats)


def _overlapping_pair() -> list[tuple[int, QgsGeometry]]:
    # areas 100 and 60, overlapping on 40
    return [(1, square(0, 0, 10, 10)), (2, square(6, 0, 12, 10))]


@pytest.mark.parametrize(
    "smaller_prevails, expected_large, expected_small",
    [(True, 60.0, 60.0), (False, 100.0, 20.0)],
)
def test_single_layer_overlap_is_resolved_by_the_overlap_rule(smaller_prevails, expected_large, expected_small):
    result = clean_polygons({"geotec": _overlapping_pair()}, CleanerParams(smaller_prevails=smaller_prevails))

    assert result.geometries[("geotec", 1)].area() == pytest.approx(expected_large)
    assert result.geometries[("geotec", 2)].area() == pytest.approx(expected_small)
    assert_no_overlaps(result.geometries.values())
    assert result.deleted == []
    assert result.stats.overlap_area == pytest.approx(40.0)
    assert result.stats.read == {"geotec": 2}


def test_single_layer_duplicate_is_removed():
    result = clean_polygons(
        {"geotec": [(1, square(0, 0, 10, 10)), (2, square(0, 0, 10, 10)), (3, square(20, 0, 30, 10))]},
        CleanerParams(),
    )

    assert len(result.stats.removed) == 1
    removed = result.stats.removed[0]
    assert removed in (("geotec", 1), ("geotec", 2))
    assert result.deleted == [removed]
    assert removed not in result.geometries
    assert len(result.geometries) == 2
    assert_no_overlaps(result.geometries.values())
    assert sum(g.area() for g in result.geometries.values()) == pytest.approx(200.0)


# ---------------------------------------------------------------------------
# database functions
# ---------------------------------------------------------------------------


@pytest.fixture
def db(base_project_path_current_imported, tmp_path):
    """DatabaseManager on a private copy of the project's indagini.sqlite."""
    path = tmp_path / "work_copy" / "indagini.sqlite"
    path.parent.mkdir()
    shutil.copy(base_project_path_current_imported / "db" / "indagini.sqlite", path)
    manager = DatabaseManager(path)
    manager.connect()
    yield manager
    manager.disconnect()


def _count(db, table: str) -> int:
    return db.execute_query(f'SELECT count(*) FROM "{table}"', fetch_mode="value")


def _area(db, table: str, pkuid: int) -> float:
    return db.execute_query(f'SELECT ST_Area(geom) FROM "{table}" WHERE pkuid = ?', (pkuid,), fetch_mode="value")


def _first_pkuids(db):
    stab = db.execute_query("SELECT min(pkuid) FROM stab_l1", fetch_mode="value")
    instab = db.execute_query("SELECT min(pkuid) FROM instab_l1", fetch_mode="value")
    assert stab is not None and instab is not None, "fixture project has no stab_l1/instab_l1 features"
    return stab, instab


def _shrunk_geometry(db, table: str, pkuid: int) -> QgsGeometry:
    wkb = db.execute_query(f'SELECT AsBinary(geom) FROM "{table}" WHERE pkuid = ?', (pkuid,), fetch_mode="value")
    original = QgsGeometry()
    original.fromWkb(bytes(wkb))
    geom = original.buffer(-1.0, 4)
    assert not geom.isEmpty()
    geom.convertToMultiType()
    return geom


def test_write_table_edits_updates_and_deletes(db):
    stab_id, instab_id = _first_pkuids(db)
    stab_count, instab_count = _count(db, "stab_l1"), _count(db, "instab_l1")
    new_geom = _shrunk_geometry(db, "stab_l1", stab_id)
    old_area = _area(db, "stab_l1", stab_id)
    id_z = db.execute_query("SELECT ID_z FROM stab_l1 WHERE pkuid = ?", (stab_id,), fetch_mode="value")

    write_table_edits(db, {"stab_l1": ({stab_id: new_geom}, []), "instab_l1": ({}, [instab_id])})

    assert _area(db, "stab_l1", stab_id) == pytest.approx(new_geom.area(), rel=1e-6)
    assert _area(db, "stab_l1", stab_id) < old_area
    assert _count(db, "stab_l1") == stab_count
    assert _count(db, "instab_l1") == instab_count - 1
    assert db.execute_query("SELECT ID_z FROM stab_l1 WHERE pkuid = ?", (stab_id,), fetch_mode="value") == id_z


def test_write_table_edits_is_atomic(db):
    stab_id, _ = _first_pkuids(db)
    stab_count, instab_count = _count(db, "stab_l1"), _count(db, "instab_l1")
    old_area = _area(db, "stab_l1", stab_id)
    new_geom = _shrunk_geometry(db, "stab_l1", stab_id)
    missing = -1

    with pytest.raises(ValueError):
        write_table_edits(
            db,
            {
                "stab_l1": ({stab_id: new_geom}, []),
                "instab_l1": ({missing: new_geom}, []),
            },
        )

    assert _area(db, "stab_l1", stab_id) == pytest.approx(old_area)
    assert _count(db, "stab_l1") == stab_count
    assert _count(db, "instab_l1") == instab_count


def test_restore_tables_from_backup(db, tmp_path):
    stab_id, instab_id = _first_pkuids(db)
    backup = tmp_path / "backup.sqlite"
    shutil.copy(db.db_path, backup)
    stab_count, instab_count = _count(db, "stab_l1"), _count(db, "instab_l1")
    old_area = _area(db, "stab_l1", stab_id)
    id_i = db.execute_query("SELECT ID_i FROM instab_l1 WHERE pkuid = ?", (instab_id,), fetch_mode="value")
    write_table_edits(
        db,
        {
            "stab_l1": ({stab_id: _shrunk_geometry(db, "stab_l1", stab_id)}, []),
            "instab_l1": ({}, [instab_id]),
        },
    )
    assert _area(db, "stab_l1", stab_id) != pytest.approx(old_area)

    counts = restore_tables_from_backup(db, backup, ["stab_l1", "instab_l1"])

    assert counts == {"stab_l1": stab_count, "instab_l1": instab_count}
    assert _count(db, "stab_l1") == stab_count
    assert _count(db, "instab_l1") == instab_count
    assert _area(db, "stab_l1", stab_id) == pytest.approx(old_area)
    assert db.execute_query("SELECT ID_i FROM instab_l1 WHERE pkuid = ?", (instab_id,), fetch_mode="value") == id_i
    # the backup is detached again and the connection stays usable
    assert "mzs_backup" not in [r[1] for r in db.execute_query("PRAGMA database_list")]


def test_tables_outside_the_whitelist_are_rejected(db, tmp_path):
    before = _count(db, "indagini_puntuali")
    backup = tmp_path / "backup.sqlite"
    shutil.copy(db.db_path, backup)

    with pytest.raises(ValueError):
        write_table_edits(db, {"indagini_puntuali": ({}, [1])})
    with pytest.raises(ValueError):
        restore_tables_from_backup(db, backup, ["indagini_puntuali"])

    assert _count(db, "indagini_puntuali") == before


def test_geotec_table_edits_are_accepted(db):
    pkuid = db.execute_query("SELECT min(pkuid) FROM geotec", fetch_mode="value")
    assert pkuid is not None, "fixture project has no geotec features"
    new_geom = _shrunk_geometry(db, "geotec", pkuid)
    old_area = _area(db, "geotec", pkuid)
    id_gt = db.execute_query("SELECT ID_gt FROM geotec WHERE pkuid = ?", (pkuid,), fetch_mode="value")

    write_table_edits(db, {"geotec": ({pkuid: new_geom}, [])})

    assert _area(db, "geotec", pkuid) == pytest.approx(new_geom.area(), rel=1e-6)
    assert _area(db, "geotec", pkuid) < old_area
    assert db.execute_query("SELECT ID_gt FROM geotec WHERE pkuid = ?", (pkuid,), fetch_mode="value") == id_gt
