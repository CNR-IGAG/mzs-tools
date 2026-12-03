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

"""Topological cleanup of polygon layers (e.g. Stab and Instab cleaned together, or Geotec alone).

The polygons of the layers are noded and polygonized into a planar partition of faces. Each face is assigned to one
source polygon (the priority layer first, then the smaller or the larger polygons), small polygons are absorbed by the
neighbour with the longest shared border, small gaps are filled and the faces are dissolved back into one geometry
per source.
Shared edges come from the same noding, so the output is a valid coverage.

The module does not use iface or QgsProject: it can run in worker threads.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from qgis.core import (
    Qgis,
    QgsFeedback,
    QgsGeometry,
    QgsGeometryCollection,
    QgsRectangle,
    QgsSpatialIndex,
)
from qgis.PyQt.QtCore import QCoreApplication

from .constants import NO_OVERLAPS_LAYER_GROUPS, NO_SELF_OVERLAPS_TABLES

try:
    from qgis.core import QgsNotSupportedException
except ImportError:  # pragma: no cover - older QGIS builds
    QgsNotSupportedException = Exception

if TYPE_CHECKING:
    from .db_manager import DatabaseManager

Key = tuple[str, int]  # (layer name, fid/pkuid)
COVERAGE_TOOLS_AVAILABLE = hasattr(QgsGeometry, "simplifyCoverageVW") and hasattr(QgsGeometry, "validateCoverage")

# tables written by write_table_edits and restore_tables_from_backup
CLEANABLE_TABLES = frozenset(NO_SELF_OVERLAPS_TABLES)

# Stab/Instab table pairs cleaned together, as (stab, instab)
STAB_INSTAB_TABLES = tuple((stab, instab) for instab, stab in NO_OVERLAPS_LAYER_GROUPS)

# minimum area of a change area to be reported
_CHANGE_MIN_AREA = 1e-6


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


class CleanerError(Exception):
    """Error with a user-facing (translated) message."""


class CleanerCanceled(Exception):
    """The cleanup was canceled through the feedback object."""


@dataclass(frozen=True)
class CleanerParams:
    priority_layer: str | None = None  # layer whose polygons prevail over the others (None = no layer priority)
    smaller_prevails: bool = True  # in an overlap, the smaller polygon prevails (else the larger one)
    min_area: float = 10.0  # 0 = step disabled
    delete_isolated: bool = False
    max_gap_area: float = 10.0  # 0 = step disabled
    simplify_tolerance: float = 0.0  # 0 = step disabled


@dataclass
class CleanerStats:
    read: dict[str, int]  # {layer: n} features given as input
    repaired: int = 0
    skipped: list[Key] = field(default_factory=list)  # null/empty/non-polygonal after repair: not processed
    overlap_area: float = 0.0  # total area of faces covered by more than one source
    removed: list[Key] = field(default_factory=list)  # duplicates / entirely covered
    absorbed: int = 0
    isolated: int = 0  # small parts without neighbours
    gaps_filled: int = 0
    gaps_left: int = 0
    isolated_deleted: bool = False  # the small parts without neighbours were deleted (else kept)
    simplified: bool = False
    coverage_valid: bool | None = None  # None = not checked (API unavailable)


@dataclass
class CleanerResult:
    geometries: dict[Key, QgsGeometry]  # MultiPolygon, every processed source that survives
    deleted: list[Key]  # processed sources with no output (removed + isolated deleted)
    stats: CleanerStats


@dataclass
class _Source:
    key: Key
    geom: QgsGeometry
    area: float


@dataclass
class _Part:
    key: Key
    geom: QgsGeometry
    area: float
    boundary: QgsGeometry
    face_ids: list[int]
    status: str = "big"  # big | small | absorbed | deleted


class _Progress:
    def __init__(self, feedback: QgsFeedback | None):
        self.feedback = feedback

    def set(self, value: float):
        if self.feedback is not None:
            self.feedback.setProgress(value)

    def check(self):
        if self.feedback is not None and self.feedback.isCanceled():
            raise CleanerCanceled()


def _polygon_parts(geom: QgsGeometry) -> list[QgsGeometry]:
    if geom is None or geom.isNull() or geom.isEmpty():
        return []
    return [p for p in geom.asGeometryCollection() if p.type() == Qgis.GeometryType.Polygon and not p.isEmpty()]


def _boundary(geom: QgsGeometry) -> QgsGeometry:
    return QgsGeometry(geom.constGet().boundary())


def _shared_length(a: QgsGeometry, b: QgsGeometry) -> float:
    return a.intersection(b).length()


def clean_polygons(
    layers: dict[str, list[tuple[int, QgsGeometry]]],
    params: CleanerParams,
    feedback: QgsFeedback | None = None,
) -> CleanerResult:
    """Clean the geometries of the layers ({layer: [(fid, geometry)]}, already in the working CRS) together and
    return one geometry per source."""
    progress = _Progress(feedback)
    stats = CleanerStats(
        read={layer: len(items) for layer, items in layers.items()},
        isolated_deleted=params.min_area > 0 and params.delete_isolated,
    )

    # 1. prepare: copy, drop Z/M, repair, keep only the polygon parts
    sources: list[_Source] = []
    for layer, items in layers.items():
        for fid, geom in items:
            progress.check()
            key = (layer, fid)
            if geom is None or geom.isNull() or geom.isEmpty():
                stats.skipped.append(key)
                continue
            g = QgsGeometry(geom)
            g.get().dropZValue()
            g.get().dropMValue()
            if not g.isGeosValid():
                g = g.makeValid()
                stats.repaired += 1
            parts = _polygon_parts(g)
            if not parts:
                stats.skipped.append(key)
                continue
            g = QgsGeometry.collectGeometry(parts)
            sources.append(_Source(key, g, g.area()))
    if not sources:
        raise CleanerError(tr("No valid polygon geometries to process."))
    progress.set(10)

    # 2. noding and polygonization of the boundaries into a planar partition
    noded = QgsGeometry.unaryUnion([_boundary(s.geom) for s in sources])
    if noded.isNull() or noded.isEmpty():
        raise CleanerError(tr("Noding of the polygon boundaries failed."))
    progress.check()
    faces = [f for f in QgsGeometry.polygonize([noded]).asGeometryCollection() if f.area() > 0]
    face_points = [f.pointOnSurface() for f in faces]
    progress.set(30)

    # 3. assign each face to the winning source covering it
    src_index = QgsSpatialIndex()
    engines = []
    for i, s in enumerate(sources):
        src_index.addFeature(i, s.geom.boundingBox())
        engine = QgsGeometry.createGeometryEngine(s.geom.constGet())
        engine.prepareGeometry()
        engines.append(engine)

    def priority(i: int):
        s = sources[i]
        area = s.area if params.smaller_prevails else -s.area
        return (0 if s.key[0] == params.priority_layer else 1, area, s.key[0], s.key[1])

    face_source: list[int | None] = []
    for face, point in zip(faces, face_points, strict=True):
        progress.check()
        covering = [i for i in src_index.intersects(point.boundingBox()) if engines[i].intersects(point.constGet())]
        if not covering:
            face_source.append(None)
            continue
        if len(covering) > 1:
            stats.overlap_area += face.area()
        face_source.append(min(covering, key=priority))
    progress.set(50)

    # 4. parts: the connected polygons of the faces of each source
    faces_by_source: dict[int, list[int]] = {}
    for face_id, src in enumerate(face_source):
        if src is not None:
            faces_by_source.setdefault(src, []).append(face_id)

    parts: list[_Part] = []
    face_part: dict[int, int] = {}
    for i, s in enumerate(sources):
        progress.check()
        face_ids = faces_by_source.get(i)
        if not face_ids:
            stats.removed.append(s.key)
            continue
        first = len(parts)
        for poly in _polygon_parts(QgsGeometry.unaryUnion([faces[f] for f in face_ids])):
            parts.append(_Part(s.key, poly, poly.area(), _boundary(poly), []))
        key_parts = parts[first:]
        for f in face_ids:
            point = face_points[f]
            for j, part in enumerate(key_parts, start=first):
                if part.geom.intersects(point):
                    part.face_ids.append(f)
                    face_part[f] = j
                    break

    part_index = QgsSpatialIndex()
    for j, part in enumerate(parts):
        part_index.addFeature(j, part.geom.boundingBox())

    def best_neighbour(boundary: QgsGeometry, bbox: QgsRectangle, accept, exclude: int | None = None) -> int | None:
        best, best_len = None, 0.0
        for j in sorted(part_index.intersects(bbox)):
            if j == exclude or not accept(parts[j]):
                continue
            length = _shared_length(boundary, parts[j].boundary)
            if length > best_len:
                best, best_len = j, length
        return best

    progress.set(60)

    # 5. small parts are absorbed by the neighbour with the longest shared border
    if params.min_area > 0:
        for part in parts:
            part.status = "small" if part.area < params.min_area else "big"
        pending = sorted((j for j, p in enumerate(parts) if p.status == "small"), key=lambda j: (parts[j].area, j))
        while pending:
            remaining = []
            for j in pending:
                progress.check()
                part = parts[j]
                neighbour = best_neighbour(
                    part.boundary, part.geom.boundingBox(), lambda p: p.status in ("big", "absorbed"), exclude=j
                )
                if neighbour is None:
                    remaining.append(j)
                    continue
                part.key = parts[neighbour].key
                part.status = "absorbed"
                stats.absorbed += 1
            if len(remaining) == len(pending):
                break
            pending = remaining
        for j in pending:
            stats.isolated += 1
            parts[j].status = "deleted" if params.delete_isolated else "big"
    progress.set(75)

    # 6. small gaps (holes in the partition) go to the neighbour with the longest shared border
    gap_key: dict[int, Key] = {}
    for face_id, src in enumerate(face_source):
        if src is not None:
            continue
        progress.check()
        face = faces[face_id]
        neighbour = None
        if params.max_gap_area > 0 and face.area() <= params.max_gap_area:
            neighbour = best_neighbour(_boundary(face), face.boundingBox(), lambda p: p.status != "deleted")
        if neighbour is None:
            stats.gaps_left += 1
            continue
        gap_key[face_id] = parts[neighbour].key
        stats.gaps_filled += 1
    progress.set(85)

    # 7. final face -> key mapping
    face_keys: list[tuple[int, Key]] = []
    for face_id in range(len(faces)):
        if face_id in gap_key:
            face_keys.append((face_id, gap_key[face_id]))
        elif face_id in face_part:
            part = parts[face_part[face_id]]
            if part.status != "deleted":
                face_keys.append((face_id, part.key))
    out_faces = {face_id: faces[face_id] for face_id, _ in face_keys}

    # 8. topology-preserving simplification of the faces (a valid coverage by construction)
    if params.simplify_tolerance > 0:
        if not COVERAGE_TOOLS_AVAILABLE:
            raise CleanerError(
                tr("Topology-preserving simplification requires QGIS 3.36 or later with GEOS 3.12 or later.")
            )
        progress.check()
        collection = QgsGeometryCollection()
        for face_id, _ in face_keys:
            collection.addGeometry(faces[face_id].constGet().clone())
        try:
            simplified = QgsGeometry(collection).simplifyCoverageVW(params.simplify_tolerance, False)
        except QgsNotSupportedException as e:
            raise CleanerError(
                tr("Topology-preserving simplification requires QGIS 3.36 or later with GEOS 3.12 or later.")
            ) from e
        simplified_faces = simplified.asGeometryCollection() if not simplified.isNull() else []
        if len(simplified_faces) != len(face_keys):
            raise CleanerError(tr("Coverage simplification failed."))
        for (face_id, _), g in zip(face_keys, simplified_faces, strict=True):
            out_faces[face_id] = g
        stats.simplified = True
    progress.set(92)

    # 9. dissolve the faces of each key
    faces_by_key: dict[Key, list[QgsGeometry]] = {}
    for face_id, key in face_keys:
        faces_by_key.setdefault(key, []).append(out_faces[face_id])
    geometries: dict[Key, QgsGeometry] = {}
    deleted: list[Key] = []
    for s in sources:
        progress.check()
        key_faces = faces_by_key.get(s.key)
        polys = _polygon_parts(QgsGeometry.unaryUnion(key_faces)) if key_faces else []
        if not polys:
            deleted.append(s.key)
            continue
        g = QgsGeometry.collectGeometry(polys)
        g.convertToMultiType()
        geometries[s.key] = g
    progress.set(97)

    # 10. coverage check
    if COVERAGE_TOOLS_AVAILABLE and geometries:
        collection = QgsGeometryCollection()
        for g in geometries.values():
            collection.addGeometry(g.constGet().clone())
        try:
            validity, _ = QgsGeometry(collection).validateCoverage(0.0)
            stats.coverage_valid = validity == Qgis.CoverageValidityResult.Valid
        except QgsNotSupportedException:
            stats.coverage_valid = None
    progress.set(100)

    return CleanerResult(geometries, deleted, stats)


def build_edits(
    originals: dict[int, QgsGeometry], result: CleanerResult, layer: str
) -> tuple[dict[int, QgsGeometry], list[int]]:
    """Return the geometry updates and the deletions of one layer, comparing the result with the originals."""
    updates = {
        fid: g
        for (lyr, fid), g in result.geometries.items()
        if lyr == layer and not topologically_equal(g, originals[fid])
    }
    deletes = [fid for (lyr, fid) in result.deleted if lyr == layer]
    return updates, deletes


def topologically_equal(a: QgsGeometry, b: QgsGeometry) -> bool:
    # isGeosEqual is deprecated in QGIS 4 in favour of isTopologicallyEqual (not available in QGIS 3)
    if hasattr(a, "isTopologicallyEqual"):
        return a.isTopologicallyEqual(b)
    return a.isGeosEqual(b)


def change_areas(
    originals: dict[int, QgsGeometry], updates: dict[int, QgsGeometry], deletes: list[int]
) -> list[tuple[int, str, QgsGeometry]]:
    """Return the (fid, "added"|"removed"|"deleted", geometry) areas changed by the edits."""
    changes: list[tuple[int, str, QgsGeometry]] = []
    for fid, new in updates.items():
        orig = originals[fid]
        if not orig.isGeosValid():
            orig = orig.makeValid()
        for kind, diff in (("added", new.difference(orig)), ("removed", orig.difference(new))):
            polys = _polygon_parts(diff)
            if polys and sum(p.area() for p in polys) > _CHANGE_MIN_AREA:
                g = QgsGeometry.collectGeometry(polys)
                g.convertToMultiType()
                changes.append((fid, kind, g))
    for fid in deletes:
        changes.append((fid, "deleted", QgsGeometry(originals[fid])))
    return changes


def format_summary(stats: CleanerStats) -> str:
    lines = [
        tr("Features read: {0}").format(", ".join(f"{layer} {n}" for layer, n in stats.read.items())),
        tr("Geometries repaired: {0}").format(stats.repaired),
        tr("Features skipped (empty or non-polygonal geometry): {0}").format(len(stats.skipped)),
        tr("Overlapping area resolved: {0:.2f}").format(stats.overlap_area),
        tr("Features removed (duplicates or entirely covered): {0}").format(len(stats.removed)),
        tr("Small polygons absorbed: {0}; without neighbours: {1} ({2})").format(
            stats.absorbed, stats.isolated, tr("deleted") if stats.isolated_deleted else tr("kept")
        ),
        tr("Gaps filled: {0}; gaps left: {1}").format(stats.gaps_filled, stats.gaps_left),
    ]
    if stats.simplified:
        lines.append(tr("Topology-preserving simplification applied"))
    if stats.coverage_valid is None:
        valid = tr("not checked")
    elif stats.coverage_valid:
        valid = tr("yes")
    else:
        valid = tr("no")
    lines.append(tr("Valid coverage: {0}").format(valid))
    return "\n".join(lines)


def _check_tables(tables) -> None:
    for t in tables:
        if t not in CLEANABLE_TABLES:
            raise ValueError(f"Table {t} cannot be cleaned")


def write_table_edits(db: DatabaseManager, edits: dict[str, tuple[dict[int, QgsGeometry], list[int]]]) -> None:
    """Write the geometry updates and the deletions of the tables in one transaction (all or nothing)."""
    _check_tables(edits)
    with db.transaction() as cur:
        for table, (updates, deletes) in edits.items():
            cur.execute(
                "SELECT srid FROM geometry_columns WHERE f_table_name = ? AND f_geometry_column = 'geom'", (table,)
            )
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"{table}: geometry column not found")
            srid = row[0]
            for pkuid, geom in updates.items():
                cur.execute(
                    f'UPDATE "{table}" SET geom = GeomFromWKB(?, ?) WHERE pkuid = ?',  # nosec B608
                    (bytes(geom.asWkb()), srid, pkuid),
                )
                if cur.rowcount != 1:
                    raise ValueError(f"{table}: feature {pkuid} not found")
            for pkuid in deletes:
                cur.execute(f'DELETE FROM "{table}" WHERE pkuid = ?', (pkuid,))  # nosec B608


def restore_tables_from_backup(db: DatabaseManager, backup_path: Path, tables: Sequence[str]) -> dict[str, int]:
    """Replace all the rows of the tables with those of a database backup. Return the restored row counts."""
    _check_tables(tables)
    db.connection.execute("ATTACH DATABASE ? AS mzs_backup", (str(backup_path),))
    try:
        columns: dict[str, list[str]] = {}
        for t in tables:
            main_cols = [r[1] for r in db.connection.execute(f'PRAGMA main.table_info("{t}")')]
            backup_cols = [r[1] for r in db.connection.execute(f'PRAGMA mzs_backup.table_info("{t}")')]
            if not backup_cols:
                raise ValueError(tr("Table {} not found in the backup.").format(t))
            if set(main_cols) != set(backup_cols):
                raise ValueError(tr("Table {} in the backup has a different structure.").format(t))
            columns[t] = main_cols
        counts: dict[str, int] = {}
        with db.transaction() as cur:
            for t, cols in columns.items():
                col_list = ", ".join(f'"{c}"' for c in cols)
                cur.execute(f'DELETE FROM main."{t}"')  # nosec B608
                cur.execute(
                    f'INSERT INTO main."{t}" ({col_list}) SELECT {col_list} FROM mzs_backup."{t}"'  # nosec B608
                )
                cur.execute(f'SELECT count(*) FROM main."{t}"')  # nosec B608
                counts[t] = cur.fetchone()[0]
    finally:
        db.connection.execute("DETACH DATABASE mzs_backup")
    return counts
