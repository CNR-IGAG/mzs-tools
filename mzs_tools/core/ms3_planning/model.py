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

"""MS3 survey planning: data model and the four planning modules (complete surveys, Control Point network,
survey association, per-zone synthesis).

The modules work on plain dataclasses, never on layers or the QGIS project, so they can run in worker threads.

Algorithms: Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E., Ortolano, G., & Catalano, S. (2026).
Python modules for GIS-based planning of Level 3 Seismic Microzonation investigation campaigns (Version 1.0.0).
Zenodo. https://doi.org/10.5281/zenodo.18214590
"""

import math
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, fields
from datetime import datetime
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeedback,
    QgsGeometry,
    QgsPointXY,
    QgsSpatialIndex,
)
from qgis.PyQt.QtCore import QCoreApplication


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

# stored labels: data identifiers, they stay Italian
QUALITY_LABELS: dict[int | None, str] = {1: "Alta", 2: "Media", 3: "Bassa"}
NO_QUALITY = "ND"

ZONE_STAB = "STAB"
ZONE_INSTAB = "INSTAB"
ZONE_NONE = "ND"

# safety limit on the number of cells of a grid
MAX_GRID_CELLS = 5_000_000

ZONE_TABLES = {"l1": ("stab_l1", "instab_l1"), "l23": ("stab_l23", "instab_l23")}

DEFAULT_TYPES_PC1 = ("S", "SS", "SC", "DH", "MASW")
DEFAULT_TYPES_PC2 = ("HVSR",)
TOTAL_REFERENCE = "TOT"

TABLES = (
    "indagini_puntuali_complete",
    "indagini_lineari_complete",
    "pc_tipo1",
    "pc_tipo2",
    "pc_associati_tipo1",
    "pc_associati_tipo2",
    "report_mops",
    "report_instab",
    "zone_stabili_report",
    "zone_instabili_report",
)
PARAMS_TABLE = "ms3_parametri"

ALGORITHM_CITATION = (
    "Porchia, A., D'Agostino, A., Tortorici, G., Peronace, E., Ortolano, G., & Catalano, S. (2026). "
    "Python modules for GIS-based planning of Level 3 Seismic Microzonation investigation campaigns "
    "(Version 1.0.0). Zenodo. https://doi.org/10.5281/zenodo.18214590"
)
ALGORITHM_DOI = "https://doi.org/10.5281/zenodo.18214590"

AUTO_GPKG_NAME_RE = re.compile(r"^MS3_plan_\d{8}_\d{6}\.gpkg$")

# loops check for cancellation every this many iterations
_CANCEL_EVERY = 200


def default_gpkg_name(now: datetime) -> str:
    return now.strftime("MS3_plan_%Y%m%d_%H%M%S.gpkg")


# ---------------------------------------------------------------------------
# errors
# ---------------------------------------------------------------------------


class PlanningError(Exception):
    """Invalid data or parameters; the message is already translated and shown to the user."""


class PlanningCanceled(Exception):
    """The user canceled the run."""


# ---------------------------------------------------------------------------
# parameters
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlanningParams:
    zone_level: str = "l1"  # "l1" | "l23"
    cell1: float = 1000.0
    cell2: float = 500.0
    pc_in_instab: bool = False
    add_type3: bool = True
    types_pc1: tuple[str, ...] = DEFAULT_TYPES_PC1
    types_pc2: tuple[str, ...] = DEFAULT_TYPES_PC2
    filter_quality: bool = True
    min_quality: int = 1  # 1..3
    missing_quality: int | None = 3  # 1/2/3, None = always excluded
    use_diagonal: bool = True
    tolerance: float = 1.05
    surveys_in_instab: bool = False
    reference_type: str = "S"  # a type code or TOTAL_REFERENCE


@dataclass(frozen=True)
class PlanningOutputOptions:
    gpkg_path: Path
    tables: tuple[str, ...] = TABLES
    csv: bool = False
    html_report: bool = True


@dataclass(frozen=True)
class PlanningArea:
    geom: QgsGeometry  # in the DB CRS, valid
    name: str
    source: str


def params_from_dict(d: dict) -> PlanningParams:
    """Build the parameters from a dict (JSON load): unknown keys are ignored, missing ones take the defaults."""
    names = {f.name for f in fields(PlanningParams)}
    kwargs = {}
    for key, value in d.items():
        if key not in names:
            continue
        kwargs[key] = tuple(value) if isinstance(value, list) else value
    return PlanningParams(**kwargs)


def parse_types(text: str | None) -> tuple[str, ...]:
    """'S, ss;DH' -> ('S', 'SS', 'DH'): upper case, no duplicates."""
    out: list[str] = []
    for t in re.split(r"[,;\s]+", text or ""):
        t = t.strip().upper()
        if t and t not in out:
            out.append(t)
    return tuple(out)


def parse_quality(value) -> int | None:
    """Quality class from an `attend_mis` value ('1', '1.0', '1,0'): None unless it is in 1..3."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        q = int(float(text.replace(",", ".")))
    except (TypeError, ValueError, OverflowError):
        return None
    return q if q in QUALITY_LABELS else None


def search_radius(cell: float, use_diagonal: bool, tolerance: float) -> float:
    base = cell * math.sqrt(2.0) / 2.0 if use_diagonal else cell / 2.0
    return base * tolerance


def _polygonal(g: QgsGeometry | None) -> QgsGeometry | None:
    """Only the polygonal part of a geometry, None when there is none."""
    if g is None or g.isNull() or g.isEmpty():
        return None
    if g.type() == Qgis.GeometryType.Polygon:
        return g
    parts = [p for p in g.asGeometryCollection() if p.type() == Qgis.GeometryType.Polygon]
    if not parts:
        return None
    return QgsGeometry.collectGeometry(parts)


def _valid_polygonal(g: QgsGeometry | None) -> QgsGeometry | None:
    if g is None or g.isNull() or g.isEmpty():
        return None
    if not g.isGeosValid():
        g = g.makeValid()
    return _polygonal(g)


def union_area(geometries: Iterable[QgsGeometry], transform: QgsCoordinateTransform | None) -> QgsGeometry:
    """Valid union of the study area polygons, transformed to the DB CRS when a transform is given."""
    geoms = []
    for geom in geometries:
        if geom is None or geom.isNull() or geom.isEmpty():
            continue
        g = QgsGeometry(geom)
        if transform is not None:
            g.transform(transform)
        g = _valid_polygonal(g)
        if g is not None:
            geoms.append(g)
    if not geoms:
        raise PlanningError(tr("The MS3 study area layer has no valid polygon"))
    union = QgsGeometry.unaryUnion(geoms)
    if union.isNull() or union.isEmpty():
        raise PlanningError(tr("The MS3 study area layer has no valid polygon"))
    if not union.isGeosValid():
        union = union.makeValid()
    return union


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------


@dataclass
class Survey:
    survey_id: str
    site_id: str
    type: str
    family: str  # "P" | "L"
    geom: QgsGeometry
    quality: int | None  # worst attend_mis, None when missing


@dataclass
class Zone:
    value: str | None
    geom: QgsGeometry


@dataclass
class PlanningInput:
    crs: QgsCoordinateReferenceSystem
    point_surveys: list[Survey] = field(default_factory=list)
    line_surveys: list[Survey] = field(default_factory=list)
    stab_zones: list[Zone] = field(default_factory=list)
    instab_zones: list[Zone] = field(default_factory=list)
    zone_tables: tuple[str, str] = ZONE_TABLES["l1"]
    comuni: list[str] = field(default_factory=list)
    db_version: str = ""
    n_point_sites: int = 0
    n_line_sites: int = 0
    n_point_surveys_db: int = 0
    n_line_surveys_db: int = 0
    dropped_no_site: dict[str, int] = field(default_factory=lambda: {"P": 0, "L": 0})
    dropped_no_id: dict[str, int] = field(default_factory=lambda: {"P": 0, "L": 0})
    known_types: dict[str, str] = field(default_factory=dict)


@dataclass
class CompleteSurvey:
    survey: Survey
    quality: int | None
    tipo_z: str | None
    tipo_i: str | None
    zone: str  # ZONE_STAB | ZONE_INSTAB | ZONE_NONE

    @property
    def quality_label(self) -> str:
        return QUALITY_LABELS.get(self.quality, NO_QUALITY)


@dataclass
class ControlPoint:
    geom: QgsGeometry
    pc_type: str  # "1" | "2" | "3"
    tipo_z: str | None
    tipo_i: str | None

    @property
    def zone_flag(self) -> str:
        if self.tipo_z is not None:
            return "stab"
        if self.tipo_i is not None:
            return "instab"
        return "none"


@dataclass
class AssociatedPoint:
    point: ControlPoint
    counts: dict[str, int]
    survey_ids: tuple[str, ...]
    quality: int | None  # worst quality of the associated surveys

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def quality_label(self) -> str:
        return QUALITY_LABELS.get(self.quality, NO_QUALITY)


@dataclass
class ZoneSummary:
    value: str
    counts: dict[str, int]
    survey_ids: tuple[str, ...]
    geom: QgsGeometry | None

    @property
    def total(self) -> int:
        return sum(self.counts.values())


@dataclass
class PlanningResult:
    params: PlanningParams
    area: PlanningArea
    input: PlanningInput
    point_surveys: list[CompleteSurvey] = field(default_factory=list)
    line_surveys: list[CompleteSurvey] = field(default_factory=list)
    pc1: list[ControlPoint] = field(default_factory=list)
    pc2: list[ControlPoint] = field(default_factory=list)
    clipped_stab: list[Zone] = field(default_factory=list)
    clipped_instab: list[Zone] = field(default_factory=list)
    assoc1: list[AssociatedPoint] = field(default_factory=list)
    assoc2: list[AssociatedPoint] = field(default_factory=list)
    types_pc1: list[str] = field(default_factory=list)
    types_pc2: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    style_field: str = ""
    report_mops: list[ZoneSummary] = field(default_factory=list)
    report_instab: list[ZoneSummary] = field(default_factory=list)
    zones_stab: list[ZoneSummary] = field(default_factory=list)
    zones_instab: list[ZoneSummary] = field(default_factory=list)
    gpkg_path: Path | None = None
    tables_written: tuple[str, ...] = ()
    report_path: Path | None = None
    csv_paths: list[Path] = field(default_factory=list)
    duration_s: float = 0.0
    messages: list[tuple[int, str]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# context
# ---------------------------------------------------------------------------


class PlanningContext:
    """Log, progress and cancellation."""

    def __init__(
        self,
        feedback: QgsFeedback | None = None,
        log: Callable[[str, int], None] | None = None,
    ):
        self.feedback = feedback
        self.log = log
        self.messages: list[tuple[int, str]] = []

    def _emit(self, msg: str, level: int) -> None:
        self.messages.append((level, msg))
        if self.log is not None:
            self.log(msg, level)

    def info(self, msg: str) -> None:
        self._emit(msg, 0)

    def warn(self, msg: str) -> None:
        self._emit(msg, 1)

    def check_cancel(self) -> None:
        if self.feedback is not None and self.feedback.isCanceled():
            raise PlanningCanceled()

    def progress(self, value: float) -> None:
        if self.feedback is not None:
            self.feedback.setProgress(value)


# ---------------------------------------------------------------------------
# spatial helpers
# ---------------------------------------------------------------------------


def _index_add(index: QgsSpatialIndex, fid: int, geom: QgsGeometry) -> None:
    f = QgsFeature(fid)
    f.setGeometry(geom)
    index.addFeature(f)


class ZoneIndex:
    """Spatial index of polygons with an attribute value."""

    def __init__(self, zones: Iterable[Zone]):
        self.items: dict[int, tuple[QgsGeometry, str | None]] = {}
        self.index = QgsSpatialIndex()
        i = 0
        for zone in zones:
            g = zone.geom
            if g is None or g.isNull() or g.isEmpty():
                continue
            if not g.isGeosValid():
                g = g.makeValid()
                if g.isNull() or g.isEmpty():
                    continue
            _index_add(self.index, i, g)
            self.items[i] = (g, zone.value)
            i += 1

    def __len__(self) -> int:
        return len(self.items)

    def first(self, g: QgsGeometry) -> tuple[bool, str | None]:
        """(True, value) for the first intersected polygon (DB order), else (False, None)."""
        for cid in sorted(self.index.intersects(g.boundingBox())):
            zg, val = self.items[cid]
            if zg.intersects(g):
                return True, val
        return False, None

    def union(self) -> QgsGeometry | None:
        if not self.items:
            return None
        return QgsGeometry.unaryUnion([g for g, _ in self.items.values()])


def _clip_zones(zones: list[Zone], area: QgsGeometry) -> list[Zone]:
    """Zones clipped to the area, polygonal parts only."""
    out = []
    for zone in zones:
        g = _valid_polygonal(zone.geom)
        if g is None or not g.intersects(area):
            continue
        g = _polygonal(g.intersection(area))
        if g is None or g.isEmpty():
            continue
        out.append(Zone(zone.value, g))
    return out


# ---------------------------------------------------------------------------
# module 1: complete survey layers
# ---------------------------------------------------------------------------


def complete_surveys(
    data: PlanningInput, params: PlanningParams, ctx: PlanningContext
) -> tuple[list[CompleteSurvey], list[CompleteSurvey]]:
    """Add quality and zone (INSTAB > STAB > ND) to the point and line surveys."""
    ctx.info(tr("=== MODULE 1 - Complete survey layers ==="))
    idx_stab = ZoneIndex(data.stab_zones)
    idx_instab = ZoneIndex(data.instab_zones)

    out = []
    for family, surveys, label in (
        ("P", data.point_surveys, tr("Point surveys")),
        ("L", data.line_surveys, tr("Line surveys")),
    ):
        ctx.check_cancel()
        completed: list[CompleteSurvey] = []
        counts: dict[str, int] = defaultdict(int)
        n_no_quality = 0
        for n, survey in enumerate(surveys):
            if n % _CANCEL_EVERY == 0:
                ctx.check_cancel()
            if survey.quality is None:
                n_no_quality += 1
                quality = params.missing_quality
            else:
                quality = survey.quality
            zone, tipo_z, tipo_i = ZONE_NONE, None, None
            hit, val = idx_instab.first(survey.geom)
            if hit:
                zone, tipo_i = ZONE_INSTAB, val
            else:
                hit, val = idx_stab.first(survey.geom)
                if hit:
                    zone, tipo_z = ZONE_STAB, val
            counts[zone] += 1
            completed.append(CompleteSurvey(survey, quality, tipo_z, tipo_i, zone))

        ctx.info(tr("{0}: {1} surveys completed").format(label, len(completed)))
        ctx.info(
            tr("{0}: zone assigned (STAB={1}, INSTAB={2}, ND={3})").format(
                label, counts[ZONE_STAB], counts[ZONE_INSTAB], counts[ZONE_NONE]
            )
        )
        if data.dropped_no_site.get(family):
            ctx.warn(
                tr("{0}: {1} surveys without a matching site (discarded)").format(label, data.dropped_no_site[family])
            )
        if data.dropped_no_id.get(family):
            ctx.warn(
                tr("{0}: {1} surveys with a null site or survey id (discarded)").format(
                    label, data.dropped_no_id[family]
                )
            )
        if n_no_quality:
            if params.missing_quality is None:
                ctx.info(tr("{0}: {1} surveys without attend_mis: excluded").format(label, n_no_quality))
            else:
                ctx.info(
                    tr("{0}: {1} surveys without attend_mis: quality {2}").format(
                        label, n_no_quality, QUALITY_LABELS.get(params.missing_quality, NO_QUALITY)
                    )
                )
        out.append(completed)
    return out[0], out[1]


# ---------------------------------------------------------------------------
# module 2: Control Point network
# ---------------------------------------------------------------------------


def _grid_size(rect, cell: float) -> tuple[int, int]:
    nx = max(1, int(math.ceil(rect.width() / cell)))
    ny = max(1, int(math.ceil(rect.height() / cell)))
    if nx * ny > MAX_GRID_CELLS:
        raise PlanningError(
            tr(
                "A grid with step {0} m would have {1} cells: the step is too small or the area too large "
                "(check the CRS as well)"
            ).format(f"{cell:g}", nx * ny)
        )
    return nx, ny


def _grid_centroids(rect, cell: float):
    """Cell centres of the grid anchored at the top-left corner of the rect."""
    nx, ny = _grid_size(rect, cell)
    x0, y0 = rect.xMinimum(), rect.yMaximum()
    for j in range(ny):
        y = y0 - (j + 0.5) * cell
        for i in range(nx):
            yield QgsPointXY(x0 + (i + 0.5) * cell, y)


def _type3_points(
    zone_idx: ZoneIndex,
    pc_points: list[QgsPointXY],
    instab_union: QgsGeometry | None,
    exclude_instab: bool,
    label: str,
    ctx: PlanningContext,
) -> list[tuple[QgsGeometry, str | None]]:
    """pointOnSurface for each zone polygon that contains no grid PC.

    With `exclude_instab` the point is searched in the part of the polygon outside the instab zones.
    """
    pidx = QgsSpatialIndex()
    for i, p in enumerate(pc_points):
        _index_add(pidx, i, QgsGeometry.fromPointXY(p))

    out, skipped = [], 0
    for n, (zg, val) in enumerate(zone_idx.items.values()):
        if n % _CANCEL_EVERY == 0:
            ctx.check_cancel()
        covered = any(zg.intersects(QgsGeometry.fromPointXY(pc_points[c])) for c in pidx.intersects(zg.boundingBox()))
        if covered:
            continue
        target = zg
        if exclude_instab and instab_union is not None and zg.intersects(instab_union):
            target = zg.difference(instab_union)
            if target.isNull() or target.isEmpty() or target.area() <= 0:
                skipped += 1
                continue
        pt = target.pointOnSurface()
        if pt.isNull() or pt.isEmpty():
            continue
        out.append((pt, val))
    ctx.info(tr("{0}: {1} type 3 PC").format(label, len(out)))
    if skipped:
        ctx.info(tr("{0} polygons fully covered by unstable zones excluded from type 3 PC").format(skipped))
    return out


def control_points(
    area: QgsGeometry,
    stab: list[Zone],
    instab: list[Zone],
    params: PlanningParams,
    crs: QgsCoordinateReferenceSystem,
    ctx: PlanningContext,
) -> tuple[list[ControlPoint], list[ControlPoint], list[Zone], list[Zone]]:
    """Grid PC of type 1 and 2 plus type 3 points, with the zones clipped to the area."""
    ctx.info(tr("=== MODULE 2 - Control Point network ==="))
    if crs.isValid() and crs.isGeographic():
        raise PlanningError(
            tr("The study CRS is geographic ({0}): grid steps and radii are in metres, use a projected CRS").format(
                crs.authid()
            )
        )
    if params.cell1 <= 0 or params.cell2 <= 0:
        raise PlanningError(tr("Grid steps must be greater than 0"))

    rect = area.boundingBox()
    # fail early, before any heavy work
    _grid_size(rect, params.cell1)
    _grid_size(rect, params.cell2)

    clipped_stab = _clip_zones(stab, area)
    clipped_instab = _clip_zones(instab, area)
    stab_idx = ZoneIndex(clipped_stab)
    instab_idx = ZoneIndex(clipped_instab)
    instab_union = instab_idx.union()
    ctx.info(
        tr("Clipped to the MS3 area: {0} stable zones, {1} unstable zones").format(len(stab_idx), len(instab_idx))
    )

    engine = QgsGeometry.createGeometryEngine(area.constGet())
    engine.prepareGeometry()

    results = []
    for pc_type, cell in (("1", params.cell1), ("2", params.cell2)):
        ctx.check_cancel()
        pts: list[QgsPointXY] = []
        n_raw = 0
        for p in _grid_centroids(rect, cell):
            if n_raw % _CANCEL_EVERY == 0:
                ctx.check_cancel()
            n_raw += 1
            pg = QgsGeometry.fromPointXY(p)
            if not engine.intersects(pg.constGet()):
                continue
            if not params.pc_in_instab:
                hit, _ = instab_idx.first(pg)
                if hit:
                    continue
            pts.append(p)
        ctx.info(
            tr("Grid {0} m: {1} cells, {2} valid type {3} PC ({4})").format(
                f"{cell:g}",
                n_raw,
                len(pts),
                pc_type,
                tr("unstable zones included") if params.pc_in_instab else tr("outside unstable zones"),
            )
        )

        points: list[ControlPoint] = []
        for n, p in enumerate(pts):
            if n % _CANCEL_EVERY == 0:
                ctx.check_cancel()
            g = QgsGeometry.fromPointXY(p)
            tipo_i = None
            if params.pc_in_instab:
                _, tipo_i = instab_idx.first(g)
            # INSTAB takes priority over STAB, as for the survey zones
            tipo_z = None
            if tipo_i is None:
                _, tipo_z = stab_idx.first(g)
            points.append(ControlPoint(g, pc_type, tipo_z, tipo_i))

        if params.add_type3:
            for g, tipo_z in _type3_points(
                stab_idx,
                pts,
                instab_union,
                not params.pc_in_instab,
                tr("Type {0} PC, stable zones").format(pc_type),
                ctx,
            ):
                points.append(ControlPoint(g, "3", tipo_z, None))
            if params.pc_in_instab:
                for g, tipo_i in _type3_points(
                    instab_idx, pts, None, False, tr("Type {0} PC, unstable zones").format(pc_type), ctx
                ):
                    points.append(ControlPoint(g, "3", None, tipo_i))

        ctx.info(tr("Type {0} PC network: {1} points in total").format(pc_type, len(points)))
        results.append(points)
    return results[0], results[1], clipped_stab, clipped_instab


# ---------------------------------------------------------------------------
# module 3: survey association
# ---------------------------------------------------------------------------


def _coherent(point: ControlPoint, survey: CompleteSurvey) -> bool:
    if point.tipo_z is not None:
        return survey.tipo_z is not None and survey.tipo_z == point.tipo_z
    if point.tipo_i is not None:
        return survey.tipo_i is not None and survey.tipo_i == point.tipo_i
    return True  # unclassified PC: no constraint


def associate(
    points: list[ControlPoint],
    surveys: list[CompleteSurvey],
    types: tuple[str, ...],
    radius: float,
    params: PlanningParams,
    ctx: PlanningContext,
) -> list[AssociatedPoint]:
    """Associate to each PC the surveys of the given types within the radius (point and line surveys alike)."""
    ctx.check_cancel()
    index = QgsSpatialIndex()
    records: list[CompleteSurvey] = []
    for cs in surveys:
        if cs.survey.type not in types:
            continue
        g = cs.survey.geom
        if g is None or g.isNull() or g.isEmpty():
            continue
        _index_add(index, len(records), g)
        records.append(cs)
    ctx.info(tr("Survey index: {0} surveys of the active types").format(len(records)))

    out: list[AssociatedPoint] = []
    n_with = 0
    for n, point in enumerate(points):
        if n % _CANCEL_EVERY == 0:
            ctx.check_cancel()
        g = point.geom
        counts = {t: 0 for t in types}
        ids: set[str] = set()
        qualities: list[int] = []
        rect = g.boundingBox().buffered(radius)
        for rid in index.intersects(rect):
            cs = records[rid]
            if g.distance(cs.survey.geom) > radius:
                continue
            if not params.surveys_in_instab and cs.zone == ZONE_INSTAB:
                continue
            if cs.quality is None:
                continue
            if params.filter_quality and cs.quality > params.min_quality:
                continue
            if not _coherent(point, cs):
                continue
            if cs.survey.survey_id in ids:
                continue
            ids.add(cs.survey.survey_id)
            qualities.append(cs.quality)
            counts[cs.survey.type] += 1
        if ids:
            n_with += 1
        out.append(AssociatedPoint(point, counts, tuple(sorted(ids)), max(qualities) if qualities else None))

    ctx.info(
        tr("{0} PC processed, {1} with at least one associated survey (radius {2} m)").format(
            len(out), n_with, f"{radius:.1f}"
        )
    )
    return out


# ---------------------------------------------------------------------------
# module 4: per-zone synthesis
# ---------------------------------------------------------------------------


def warn_unknown_types(data: PlanningInput, params: PlanningParams, ctx: PlanningContext) -> None:
    """Warn about configured survey types missing from the Standard MS lookup tables."""
    for t in sorted(set(params.types_pc1) | set(params.types_pc2)):
        if t not in data.known_types:
            ctx.warn(tr("Survey type {0} is not in the Standard MS survey types: check the configuration").format(t))


def _zone_report(
    assoc_points: list[AssociatedPoint],
    zone_attr: str,
    type_of_id: dict[str, str],
    types: list[str],
    ctx: PlanningContext,
) -> list[ZoneSummary]:
    ids_per_zone: dict[str, set[str]] = defaultdict(set)
    for n, ap in enumerate(assoc_points):
        if n % _CANCEL_EVERY == 0:
            ctx.check_cancel()
        zone = getattr(ap.point, zone_attr)
        if zone is None or not ap.survey_ids:
            continue
        ids_per_zone[zone].update(ap.survey_ids)

    rows = []
    for zone in sorted(ids_per_zone):
        per_type: dict[str, set[str]] = {t: set() for t in types}
        for sid in ids_per_zone[zone]:
            t = type_of_id.get(sid)
            if t in per_type:
                per_type[t].add(sid)
        counts = {t: len(per_type[t]) for t in types}
        all_ids = sorted(set().union(*per_type.values()))
        rows.append(ZoneSummary(zone, counts, tuple(all_ids), None))
    return rows


def _zone_summaries(
    zones: list[Zone],
    area: QgsGeometry,
    report: list[ZoneSummary],
    types: list[str],
    label: str,
    ctx: PlanningContext,
) -> list[ZoneSummary]:
    """Zone polygons clipped to the area and dissolved by value, with the report counts (0 when no survey)."""
    groups: dict[str, list[QgsGeometry]] = defaultdict(list)
    n_null = 0
    for n, zone in enumerate(zones):
        if n % _CANCEL_EVERY == 0:
            ctx.check_cancel()
        g = _valid_polygonal(zone.geom)
        if g is None or not g.intersects(area):
            continue
        g = _polygonal(g.intersection(area))
        if g is None or g.isEmpty() or g.area() <= 0:
            continue
        if zone.value is None:
            n_null += 1
            continue
        groups[zone.value].append(g)
    if n_null:
        ctx.warn(tr("{0}: {1} polygons with a null zone value ignored").format(label, n_null))

    rows = {r.value: r for r in report}
    out = []
    for value in sorted(groups):
        g = QgsGeometry.unaryUnion(groups[value])
        g.convertToMultiType()
        row = rows.get(value)
        counts = {t: (row.counts.get(t, 0) if row else 0) for t in types}
        out.append(ZoneSummary(value, counts, row.survey_ids if row else (), g))
    ctx.info(tr("{0}: {1} zones dissolved by value").format(label, len(out)))
    return out


def summarize(
    assoc1: list[AssociatedPoint],
    assoc2: list[AssociatedPoint],
    surveys: list[CompleteSurvey],
    stab: list[Zone],
    instab: list[Zone],
    area: QgsGeometry,
    params: PlanningParams,
    ctx: PlanningContext,
) -> tuple[list[str], str, list[ZoneSummary], list[ZoneSummary], list[ZoneSummary], list[ZoneSummary]]:
    """Reports per zone and zone polygons with counts.

    Returns (types, style_field, report_mops, report_instab, zones_stab, zones_instab).
    """
    ctx.info(tr("=== MODULE 4 - Synthesis ==="))
    types = sorted(set(params.types_pc1) | set(params.types_pc2))
    if not types:
        raise PlanningError(tr("No survey type is configured for the Control Points"))

    ref = (params.reference_type or "").strip().upper()
    if ref == TOTAL_REFERENCE:
        style_field = "nTOT"
    elif ref in types:
        style_field = f"n{ref}"
    else:
        if ref:
            ctx.warn(tr("Reference type {0} is not among the report types: using {1}").format(ref, types[0]))
        style_field = f"n{types[0]}"

    type_of_id = {cs.survey.survey_id: cs.survey.type for cs in surveys}
    assoc_all = list(assoc1) + list(assoc2)

    ctx.check_cancel()
    report_mops = _zone_report(assoc_all, "tipo_z", type_of_id, types, ctx)
    report_instab = _zone_report(assoc_all, "tipo_i", type_of_id, types, ctx)
    ctx.info(
        tr("Report: {0} stable zones and {1} unstable zones with associated surveys").format(
            len(report_mops), len(report_instab)
        )
    )

    ctx.check_cancel()
    zones_stab = _zone_summaries(stab, area, report_mops, types, tr("Stable zones"), ctx)
    zones_instab = _zone_summaries(instab, area, report_instab, types, tr("Unstable zones"), ctx)
    return types, style_field, report_mops, report_instab, zones_stab, zones_instab
