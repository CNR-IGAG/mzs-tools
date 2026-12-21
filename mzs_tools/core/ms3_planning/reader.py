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

"""Reads the surveys, their quality and the stability zones for the MS3 planning from the MzS Tools database.

The planning algorithms are those of Porchia et al. (2026), "Python modules for GIS-based planning of Level 3
Seismic Microzonation investigation campaigns", doi:10.5281/zenodo.18214590 (module 1-4 inputs).
"""

from collections import Counter
from dataclasses import dataclass, field

from qgis.core import QgsCoordinateReferenceSystem, QgsGeometry
from qgis.PyQt.QtCore import QCoreApplication

from ..db_manager import DatabaseManager
from .model import (
    ZONE_TABLES,
    PlanningError,
    PlanningInput,
    Survey,
    Zone,
    parse_quality,
)


def tr(message: str) -> str:
    # pylupdate5 files module-level tr() calls under the "@default" context
    return QCoreApplication.translate("@default", message)


# (family, survey table, survey id, site table, site id, parameters table, site type table)
_FAMILIES = {
    "P": {
        "survey_table": "indagini_puntuali",
        "survey_id": "id_indpu",
        "site_table": "sito_puntuale",
        "site_id": "id_spu",
        "params_table": "parametri_puntuali",
        "type_table": "tbl_tipo_ind_p",
    },
    "L": {
        "survey_table": "indagini_lineari",
        "survey_id": "id_indln",
        "site_table": "sito_lineare",
        "site_id": "id_sln",
        "params_table": "parametri_lineari",
        "type_table": "tbl_tipo_ind_l",
    },
}


@dataclass
class TypeStats:
    code: str
    description: str
    family: str
    n: int = 0
    q1: int = 0
    q2: int = 0
    q3: int = 0
    qnd: int = 0


@dataclass
class DbSummary:
    comuni: list[str] = field(default_factory=list)
    db_version: str = ""
    crs: QgsCoordinateReferenceSystem = field(default_factory=QgsCoordinateReferenceSystem)
    n_point_sites: int = 0
    n_line_sites: int = 0
    n_point_surveys: int = 0
    n_line_surveys: int = 0
    zones: dict[str, tuple[int, int]] = field(default_factory=dict)
    types: list[TypeStats] = field(default_factory=list)
    standard_types: list[TypeStats] = field(default_factory=list)
    n_missing_quality: int = 0
    warnings: list[str] = field(default_factory=list)


def _text(value) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _geometry(blob) -> QgsGeometry | None:
    if blob is None:
        return None
    geometry = QgsGeometry()
    geometry.fromWkb(blob)
    return None if geometry.isNull() else geometry


def read_crs(db: DatabaseManager) -> QgsCoordinateReferenceSystem:
    """CRS of the project database, from the registered SRID of the point sites."""
    srid = db.execute_query(
        "SELECT srid FROM geometry_columns WHERE f_table_name = 'sito_puntuale' AND f_geometry_column = 'geom'",
        fetch_mode="value",
    )
    if not srid:
        raise PlanningError(tr("The coordinate reference system of the database cannot be determined"))
    return QgsCoordinateReferenceSystem(f"EPSG:{srid}")


def _read_quality(db: DatabaseManager, family: str) -> dict[str, int]:
    """Worst (highest) attend_mis class of each survey, ignoring missing or invalid values."""
    source = _FAMILIES[family]
    quality: dict[str, int] = {}
    for survey_id, value in db.execute_query(
        f"SELECT {source['survey_id']}, attend_mis FROM {source['params_table']}"  # nosec B608
    ):
        parsed = parse_quality(value)
        key = _text(survey_id)
        if key is None or parsed is None:
            continue
        quality[key] = max(quality.get(key, parsed), parsed)
    return quality


def _read_surveys(db: DatabaseManager, family: str) -> tuple[list[Survey], int, int]:
    """Surveys with their site geometry, and the numbers of surveys dropped without id or without site."""
    source = _FAMILIES[family]
    quality = _read_quality(db, family)
    surveys: list[Survey] = []
    no_id = no_site = 0
    for survey_id, site_id, survey_type, blob in db.execute_query(
        f"SELECT i.{source['survey_id']}, i.{source['site_id']}, TRIM(i.tipo_ind), ST_AsBinary(s.geom) "  # nosec B608
        f"FROM {source['survey_table']} i "
        f"LEFT JOIN {source['site_table']} s ON s.{source['site_id']} = i.{source['site_id']} "
        "ORDER BY i.pkuid"
    ):
        survey_id = _text(survey_id)
        if survey_id is None:
            no_id += 1
            continue
        geometry = _geometry(blob)
        if geometry is None:
            no_site += 1
            continue
        surveys.append(
            Survey(
                survey_id=survey_id,
                site_id=_text(site_id) or "",
                type=(_text(survey_type) or "").upper(),
                family=family,
                geom=geometry,
                quality=quality.get(survey_id),
            )
        )
    return surveys, no_id, no_site


def _read_zones(db: DatabaseManager, table: str, value_field: str) -> list[Zone]:
    if not db.table_exists(table):
        return []
    zones = []
    for value, blob in db.execute_query(
        f"SELECT {value_field}, ST_AsBinary(geom) FROM {table} ORDER BY pkuid"  # nosec B608
    ):
        geometry = _geometry(blob)
        if geometry is not None:
            zones.append(Zone(_text(value), geometry))
    return zones


def _read_known_types(db: DatabaseManager) -> dict[str, str]:
    known: dict[str, str] = {}
    for source in _FAMILIES.values():
        if not db.table_exists(source["type_table"]):
            continue
        for code, description in db.execute_query(f"SELECT cod, descrizione FROM {source['type_table']}"):  # nosec B608
            code = _text(code)
            if code is not None:
                known.setdefault(code.upper(), _text(description) or "")
    return known


def _read_comuni(db: DatabaseManager) -> list[str]:
    if not db.table_exists("comune_progetto"):
        return []
    return [
        name
        for (value,) in db.execute_query("SELECT comune FROM comune_progetto ORDER BY pkuid")
        if (name := _text(value))
    ]


def _read_db_version(db: DatabaseManager) -> str:
    if not db.table_exists("mzs_tools_version"):
        return ""
    return _text(db.execute_query("SELECT db_version FROM mzs_tools_version WHERE id = 1", fetch_mode="value")) or ""


def _count(db: DatabaseManager, table: str) -> int:
    return db.execute_query(f"SELECT COUNT(*) FROM {table}", fetch_mode="value") or 0  # nosec B608


def read_planning_input(db: DatabaseManager, zone_level: str) -> PlanningInput:
    """Reads everything the planning modules need from the project database."""
    zone_tables = ZONE_TABLES[zone_level]
    point_surveys, p_no_id, p_no_site = _read_surveys(db, "P")
    line_surveys, l_no_id, l_no_site = _read_surveys(db, "L")
    return PlanningInput(
        crs=read_crs(db),
        point_surveys=point_surveys,
        line_surveys=line_surveys,
        stab_zones=_read_zones(db, zone_tables[0], "Tipo_z"),
        instab_zones=_read_zones(db, zone_tables[1], "Tipo_i"),
        zone_tables=zone_tables,
        comuni=_read_comuni(db),
        db_version=_read_db_version(db),
        n_point_sites=_count(db, "sito_puntuale"),
        n_line_sites=_count(db, "sito_lineare"),
        n_point_surveys_db=_count(db, "indagini_puntuali"),
        n_line_surveys_db=_count(db, "indagini_lineari"),
        dropped_no_site={"P": p_no_site, "L": l_no_site},
        dropped_no_id={"P": p_no_id, "L": l_no_id},
        known_types=_read_known_types(db),
    )


def read_db_summary(db: DatabaseManager) -> DbSummary:
    """Summary of the database contents for the dialog: counts, zones, survey types and their quality."""
    try:
        crs = read_crs(db)
    except PlanningError:
        crs = QgsCoordinateReferenceSystem()
    summary = DbSummary(
        comuni=_read_comuni(db),
        db_version=_read_db_version(db),
        crs=crs,
        n_point_sites=_count(db, "sito_puntuale"),
        n_line_sites=_count(db, "sito_lineare"),
        n_point_surveys=_count(db, "indagini_puntuali"),
        n_line_surveys=_count(db, "indagini_lineari"),
    )

    for table, value_field in (
        ("stab_l1", "Tipo_z"),
        ("instab_l1", "Tipo_i"),
        ("stab_l23", "Tipo_z"),
        ("instab_l23", "Tipo_i"),
    ):
        if db.table_exists(table):
            summary.zones[table] = (
                _count(db, table),
                db.execute_query(f"SELECT COUNT(DISTINCT {value_field}) FROM {table}", fetch_mode="value") or 0,  # nosec B608
            )

    descriptions: dict[str, str] = {}
    for family, source in _FAMILIES.items():
        if not db.table_exists(source["type_table"]):
            continue
        for code, description in db.execute_query(f"SELECT cod, descrizione FROM {source['type_table']}"):  # nosec B608
            code = _text(code)
            if code is not None:
                code = code.upper()
                descriptions[code] = _text(description) or ""
                summary.standard_types.append(TypeStats(code, descriptions[code], family))

    n_total = summary.n_point_surveys + summary.n_line_surveys
    for family, source in _FAMILIES.items():
        quality = _read_quality(db, family)
        per_type: dict[str, Counter] = {}
        for survey_type, survey_id in db.execute_query(
            f"SELECT tipo_ind, {source['survey_id']} FROM {source['survey_table']}"  # nosec B608
        ):
            survey_type = (_text(survey_type) or "").upper()
            if not survey_type:
                continue
            value = quality.get(_text(survey_id) or "")
            per_type.setdefault(survey_type, Counter())[value] += 1
            if value is None:
                summary.n_missing_quality += 1
        for survey_type, counter in per_type.items():
            summary.types.append(
                TypeStats(
                    survey_type,
                    descriptions.get(survey_type, ""),
                    family,
                    sum(counter.values()),
                    counter.get(1, 0),
                    counter.get(2, 0),
                    counter.get(3, 0),
                    counter.get(None, 0),
                )
            )
        orphans = (
            db.execute_query(
                f"SELECT COUNT(*) FROM {source['survey_table']} i WHERE NOT EXISTS "  # nosec B608
                f"(SELECT 1 FROM {source['site_table']} s WHERE s.{source['site_id']} = i.{source['site_id']})",
                fetch_mode="value",
            )
            or 0
        )
        if orphans:
            if family == "P":
                message = tr("{0} point surveys without a matching site (they will be ignored).")
            else:
                message = tr("{0} line surveys without a matching site (they will be ignored).")
            summary.warnings.append(message.format(orphans))

    summary.types.sort(key=lambda t: (t.family, t.code))
    if n_total and summary.n_missing_quality:
        summary.warnings.append(
            tr(
                "attend_mis is missing for {0} surveys out of {1}: choose in the Criteria tab how to treat them."
            ).format(summary.n_missing_quality, n_total)
        )
    return summary


def count_sites_in_area(db: DatabaseManager, area: QgsGeometry) -> tuple[int, int]:
    """Number of point and line sites intersecting the area (in the database CRS)."""
    engine = QgsGeometry.createGeometryEngine(area.constGet())
    engine.prepareGeometry()
    counts = []
    for table in ("sito_puntuale", "sito_lineare"):
        n = 0
        for (blob,) in db.execute_query(f"SELECT ST_AsBinary(geom) FROM {table}"):  # nosec B608
            geometry = _geometry(blob)
            if geometry is not None and engine.intersects(geometry.constGet()):
                n += 1
        counts.append(n)
    return counts[0], counts[1]
