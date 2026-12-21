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

"""Background geometric/topological checks for the project dashboard."""

from collections import defaultdict
from collections.abc import Callable

from qgis.core import (
    QgsFeatureRequest,
    QgsGeometry,
    QgsSpatialIndex,
    QgsTask,
    QgsVectorLayer,
    QgsVectorLayerFeatureSource,
)
from qgis.PyQt.QtCore import QCoreApplication

from ...core.constants import NO_OVERLAPS_LAYER_GROUPS, NO_SELF_OVERLAPS_TABLES
from ...plugin_utils.logging import MzSToolsLogger
from .stats_model import CheckDef, CheckItem, CheckResult

GEOMETRY_TABLES = (
    "sito_puntuale",
    "sito_lineare",
    "stab_l1",
    "instab_l1",
    "isosub_l1",
    "stab_l23",
    "instab_l23",
    "isosub_l23",
    "geotec",
    "forme",
    "elineari",
    "epuntuali",
    "geoidr",
)
OVERLAP_TOLERANCE_M2 = 0.01
COVERAGE_TOLERANCE_M2 = 1.0

# (pkuid, geometry) pairs, as handled by the pure functions
FeatureGeoms = list[tuple[int, QgsGeometry]]
# (pkuid, geometry, id label) tuples, as loaded by the task
LoadedFeatures = list[tuple[int, QgsGeometry, str | None]]


def _usable(geom: QgsGeometry) -> bool:
    return not (geom.isNull() or geom.isEmpty()) and geom.isGeosValid()


def find_invalid(features: FeatureGeoms, is_canceled: Callable[[], bool] = lambda: False) -> list[tuple[int, str]]:
    """Return (pkuid, "empty" | "invalid") for the empty or invalid geometries.

    Stops and returns the partial list when ``is_canceled()`` is true.
    """
    result = []
    for pk, geom in features:
        if is_canceled():
            return result
        if geom.isNull() or geom.isEmpty():
            result.append((pk, "empty"))
        elif not geom.isGeosValid():
            result.append((pk, "invalid"))
    return result


def find_overlaps(
    features_a: FeatureGeoms,
    features_b: FeatureGeoms | None = None,
    tolerance: float = OVERLAP_TOLERANCE_M2,
    is_canceled: Callable[[], bool] = lambda: False,
) -> list[tuple[int, int, float]]:
    """Return (pk_a, pk_b, overlap area) for overlapping polygons.

    With ``features_b`` None the layer is checked against itself, and each pair is reported once.
    Stops and returns the partial list when ``is_canceled()`` is true.
    """
    same_layer = features_b is None
    others = features_a if features_b is None else features_b

    index = QgsSpatialIndex()
    for i, (_pk, geom) in enumerate(others):
        if _usable(geom):
            index.addFeature(i, geom.boundingBox())

    result = []
    for pk_a, geom_a in features_a:
        if is_canceled():
            return result
        if not _usable(geom_a):
            continue
        for i in index.intersects(geom_a.boundingBox()):
            pk_b, geom_b = others[i]
            if same_layer and pk_b <= pk_a:
                continue
            if geom_a.intersects(geom_b):
                area = geom_a.intersection(geom_b).area()
                if area > tolerance:
                    result.append((pk_a, pk_b, area))
    return result


def find_outside(
    features: FeatureGeoms, area: QgsGeometry, is_canceled: Callable[[], bool] = lambda: False
) -> list[int]:
    """Return the pkuids of features not intersecting ``area``; empty geometries count as outside.

    Stops and returns the partial list when ``is_canceled()`` is true.
    """
    engine = QgsGeometry.createGeometryEngine(area.constGet())
    engine.prepareGeometry()
    result = []
    for pk, geom in features:
        if is_canceled():
            return result
        if geom.isNull() or geom.isEmpty() or not engine.intersects(geom.constGet()):
            result.append(pk)
    return result


def find_zones_without_sms(
    zones: list[tuple[int, int | None, QgsGeometry]],
    sms_points: list[QgsGeometry],
    code_min: int = 2001,
    code_max: int = 2099,
    is_canceled: Callable[[], bool] = lambda: False,
) -> list[tuple[int, int]]:
    """Return (code, smallest pkuid) for each zone code in range with no SMS point inside its polygons.

    Stops and returns the partial list when ``is_canceled()`` is true.
    """
    by_code: dict[int, list[tuple[int, QgsGeometry]]] = defaultdict(list)
    for pk, code, geom in zones:
        if code is not None and code_min <= code <= code_max:
            by_code[code].append((pk, geom))

    result = []
    for code in sorted(by_code):
        if is_canceled():
            return result
        polygons = by_code[code]
        satisfied = any(
            not (geom.isNull() or geom.isEmpty()) and point.intersects(geom)
            for _pk, geom in polygons
            for point in sms_points
        )
        if not satisfied:
            result.append((code, min(pk for pk, _geom in polygons)))
    return result


def find_outside_coverage(
    features: FeatureGeoms,
    coverage: QgsGeometry,
    tolerance: float = COVERAGE_TOLERANCE_M2,
    is_canceled: Callable[[], bool] = lambda: False,
) -> list[tuple[int, float]]:
    """Return (pkuid, area outside ``coverage``) for features sticking out of it by more than ``tolerance``.

    Stops and returns the partial list when ``is_canceled()`` is true.
    """
    result = []
    for pk, geom in features:
        if is_canceled():
            return result
        if geom.isNull() or geom.isEmpty():
            continue
        area = geom.difference(coverage).area()
        if area > tolerance:
            result.append((pk, area))
    return result


class GeometryChecksTask(QgsTask):
    """Run the geometric checks of the project dashboard in a background thread."""

    CHECK_COUNT = 6

    def __init__(
        self,
        sources: dict[str, tuple[QgsVectorLayerFeatureSource, str | None]],
        sms_site_ids: set[str],
        definitions: dict[str, CheckDef],
    ):
        super().__init__(self.tr("MzS Tools - geometric checks"), QgsTask.Flag.CanCancel)
        self.sources = sources
        self.sms_site_ids = sms_site_ids
        self.definitions = definitions
        self.results: list[CheckResult] = []
        self.exception: Exception | None = None
        self._features: dict[str, LoadedFeatures] = {}
        self._zone_codes: dict[int, int | None] = {}

    @staticmethod
    def tr(message: str) -> str:
        # static: also used before QgsTask.__init__; the context is the class name, as extracted by pylupdate5
        return QCoreApplication.translate("GeometryChecksTask", message)

    def run(self) -> bool:
        self.results = []
        self.exception = None
        try:
            checks = (
                ("GEO_INVALID", self._check_invalid),
                ("GEO_OVERLAP_SELF", self._check_overlap_self),
                ("GEO_OVERLAP_STAB_INSTAB", self._check_overlap_stab_instab),
                ("GEO_SITES_OUTSIDE", self._check_sites_outside),
                ("GEO_SMS_ZONES", self._check_sms_zones),
                ("GEO_L23_OUTSIDE_L1", self._check_l23_outside_l1),
            )
            for done, (check_id, check) in enumerate(checks, start=1):
                if self.isCanceled():
                    return False
                issues, notes = check()
                if self.isCanceled():
                    return False
                status = "fail" if issues else ("not_run" if notes else "pass")
                self.results.append(CheckResult(self.definitions[check_id], status, issues + notes))
                self.setProgress(100 * done / self.CHECK_COUNT)
        except Exception as e:
            self.exception = e
            return False
        return True

    # features

    def _load(self, table: str) -> LoadedFeatures | None:
        """Load (and cache) the features of a table; None when the table is not available."""
        if table in self._features:
            return self._features[table]
        if table not in self.sources:
            return None
        source, id_field = self.sources[table]
        features: LoadedFeatures = []
        for feat in source.getFeatures(QgsFeatureRequest()):
            pk = feat["pkuid"]
            if not isinstance(pk, int):
                # unsaved feature without a primary key yet
                continue
            label = feat[id_field] if id_field else None
            features.append((pk, feat.geometry(), label if isinstance(label, str) else None))
            if table == "stab_l1":
                code = feat["Tipo_z"]
                self._zone_codes[pk] = code if isinstance(code, int) else None
        self._features[table] = features
        return features

    def _geoms(self, table: str) -> FeatureGeoms | None:
        features = self._load(table)
        return None if features is None else [(pk, geom) for pk, geom, _label in features]

    def _not_found(self, table: str) -> list[CheckItem]:
        return [CheckItem(self.tr("Layer not found: {}").format(table))]

    # checks: each returns (issues, notes); the notes explain what could not be evaluated

    def _check_invalid(self) -> tuple[list[CheckItem], list[CheckItem]]:
        issues: list[CheckItem] = []
        notes: list[CheckItem] = []
        for table in GEOMETRY_TABLES:
            features = self._geoms(table)
            if features is None:
                notes += self._not_found(table)
                continue
            for pk, kind in find_invalid(features, is_canceled=self.isCanceled):
                reason = self.tr("empty geometry") if kind == "empty" else self.tr("invalid geometry")
                issues.append(CheckItem(f"{table} #{pk}: {reason}", table, pk))
        return issues, notes

    def _check_overlap_self(self) -> tuple[list[CheckItem], list[CheckItem]]:
        issues: list[CheckItem] = []
        notes: list[CheckItem] = []
        for table in NO_SELF_OVERLAPS_TABLES:
            features = self._geoms(table)
            if features is None:
                notes += self._not_found(table)
                continue
            for a, b, area in find_overlaps(features, is_canceled=self.isCanceled):
                issues.append(CheckItem(f"{table} #{a} ↔ #{b}: {area:.2f} m²", table, a))
        return issues, notes

    def _check_overlap_stab_instab(self) -> tuple[list[CheckItem], list[CheckItem]]:
        issues: list[CheckItem] = []
        notes: list[CheckItem] = []
        for instab_table, stab_table in NO_OVERLAPS_LAYER_GROUPS:
            instab = self._geoms(instab_table)
            stab = self._geoms(stab_table)
            if instab is None or stab is None:
                for table, features in ((instab_table, instab), (stab_table, stab)):
                    if features is None:
                        notes += self._not_found(table)
                continue
            for a, b, area in find_overlaps(stab, instab, is_canceled=self.isCanceled):
                issues.append(CheckItem(f"{stab_table} #{a} ↔ {instab_table} #{b}: {area:.2f} m²", stab_table, a))
        return issues, notes

    def _check_sites_outside(self) -> tuple[list[CheckItem], list[CheckItem]]:
        comune = self._geoms("comune_progetto")
        if comune is None:
            return [], self._not_found("comune_progetto")
        coverage = QgsGeometry.unaryUnion([geom for _pk, geom in comune if not (geom.isNull() or geom.isEmpty())])
        if coverage.isNull() or coverage.isEmpty():
            return [], [CheckItem(self.tr("No municipality geometry"))]

        issues: list[CheckItem] = []
        notes: list[CheckItem] = []
        for table in ("sito_puntuale", "sito_lineare"):
            features = self._load(table)
            if features is None:
                notes += self._not_found(table)
                continue
            labels = {pk: label for pk, _geom, label in features}
            geoms = [(pk, geom) for pk, geom, _label in features]
            for pk in find_outside(geoms, coverage, is_canceled=self.isCanceled):
                issues.append(CheckItem(labels[pk] or f"{table} #{pk}", table, pk))
        return issues, notes

    def _check_sms_zones(self) -> tuple[list[CheckItem], list[CheckItem]]:
        zones = self._load("stab_l1")
        sites = self._load("sito_puntuale")
        if zones is None:
            return [], self._not_found("stab_l1")
        if sites is None:
            return [], self._not_found("sito_puntuale")

        sms_points = [geom for _pk, geom, label in sites if label in self.sms_site_ids]
        zone_list = [(pk, self._zone_codes.get(pk), geom) for pk, geom, _label in zones]
        issues = [
            CheckItem(self.tr("Zone {}: no SMS survey inside its polygons").format(code), "stab_l1", pk)
            for code, pk in find_zones_without_sms(zone_list, sms_points, is_canceled=self.isCanceled)
        ]
        return issues, []

    def _check_l23_outside_l1(self) -> tuple[list[CheckItem], list[CheckItem]]:
        level1 = []
        notes: list[CheckItem] = []
        for table in ("stab_l1", "instab_l1"):
            geoms = self._geoms(table)
            if geoms is None:
                notes += self._not_found(table)
                continue
            level1.extend(geom for _pk, geom in geoms if not (geom.isNull() or geom.isEmpty()))
        if notes:
            # the coverage would be incomplete
            return [], notes
        coverage = QgsGeometry.unaryUnion(level1) if level1 else QgsGeometry()
        if coverage.isNull() or coverage.isEmpty():
            return [], [CheckItem(self.tr("No level 1 zones"))]

        issues: list[CheckItem] = []
        for table in ("stab_l23", "instab_l23"):
            features = self._geoms(table)
            if features is None:
                notes += self._not_found(table)
                continue
            for pk, area in find_outside_coverage(features, coverage, is_canceled=self.isCanceled):
                issues.append(CheckItem(f"{table} #{pk}: {area:.1f} m²", table, pk))
        return issues, notes


def create_geometry_checks_task(
    prj_manager, definitions: dict[str, CheckDef], sms_site_ids: set[str]
) -> GeometryChecksTask:
    """Build the task on the main thread, snapshotting the project layers as thread-safe feature sources."""
    project = prj_manager.current_project
    sources: dict[str, tuple[QgsVectorLayerFeatureSource, str | None]] = {}

    wanted = [(table, "editing") for table in GEOMETRY_TABLES] + [("comune_progetto", "base")]
    for table, role in wanted:
        layer_id = prj_manager.find_layer_by_table_name_role(table, role)
        layer = project.mapLayer(layer_id) if layer_id else None
        if not isinstance(layer, QgsVectorLayer):
            MzSToolsLogger.log(f"Geometric checks: layer {table} ({role}) not found", log_level=4)
            continue
        id_field = {"sito_puntuale": "id_spu", "sito_lineare": "id_sln"}.get(table)
        sources[table] = (QgsVectorLayerFeatureSource(layer), id_field)

    return GeometryChecksTask(sources, sms_site_ids, definitions)
