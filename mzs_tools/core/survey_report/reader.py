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

"""Reads the surveys, their parameters and the stab_l1 zones of a survey type from the MzS Tools database."""

from ...gui.survey_dashboard.log_model import parse_float
from ..db_manager import DatabaseManager
from .model import (
    EXCLUDED_ZONE_PARAMS,
    NO_ZONE,
    POSITIVE_PARAMS,
    ZONE_SURVEY_TYPE,
    Note,
    ParamRow,
    ReportInput,
    Survey,
    ZoneParam,
    zone_sort_key,
)

ORIGIN_POINT = "puntuale"
ORIGIN_LINE = "lineare"

ZONE_TABLE = "stab_l1"

# expression of the value of a point parameter: the support value when the value is empty
POINT_VALUE_SQL = "CASE WHEN p.valore IS NULL OR TRIM(p.valore) = '' THEN p.valore_appoggio ELSE p.valore END"

# site point of a survey: the site point, or the point midway along the site line
SITE_POINT_SQL = {
    ORIGIN_POINT: "s.geom",
    ORIGIN_LINE: "ST_Line_Interpolate_Point(s.geom, 0.5)",
}

SOURCES = {
    ORIGIN_POINT: {
        "data_sql": f"""
SELECT i.id_spu, i.id_indpu, p.tipo_parpu,
       p.prof_top, p.prof_bot, p.spessore, p.quota_slm_top, p.quota_slm_bot,
       {POINT_VALUE_SQL} AS valore,
       p.valore_appoggio, p.attend_mis, p.note_par,
       i.prof_bot, s.quota_slm
FROM indagini_puntuali i
JOIN parametri_puntuali p ON p.id_indpu = i.id_indpu
LEFT JOIN sito_puntuale s ON s.id_spu = i.id_spu
WHERE TRIM(i.tipo_ind) = ?{{extra}}
ORDER BY i.id_spu, i.id_indpu, p.tipo_parpu, p.prof_top, p.prof_bot, p.id_parpu
""",  # nosec B608 - only module constants are interpolated
        "param_filter_sql": " AND p.tipo_parpu = ?",
        "survey_sql": """
SELECT i.id_spu, i.id_indpu,
       s.ubicazione_prov, s.ubicazione_com, s.indirizzo,
       s.coord_x, s.coord_y, s.quota_slm,
       i.prof_top, i.prof_bot, i.data_ind,
       i.note_ind, i.doc_ind
FROM indagini_puntuali i
LEFT JOIN sito_puntuale s ON s.id_spu = i.id_spu
WHERE TRIM(i.tipo_ind) = ?
ORDER BY i.id_spu, i.id_indpu
""",
        "zones_sql": """
SELECT i.id_indpu, z.pkuid, z.Tipo_z
FROM indagini_puntuali i
JOIN sito_puntuale s ON s.id_spu = i.id_spu
JOIN stab_l1 z ON z.Tipo_z IS NOT NULL AND ST_Intersects(z.geom, s.geom)
WHERE TRIM(i.tipo_ind) = ?
""",
        "zone_params_sql": f"""
SELECT DISTINCT p.pkuid, z.Tipo_z, TRIM(i.tipo_ind), i.id_indpu, p.tipo_parpu, p.prof_top, p.prof_bot,
       {POINT_VALUE_SQL}
FROM indagini_puntuali i
JOIN parametri_puntuali p ON p.id_indpu = i.id_indpu
JOIN sito_puntuale s ON s.id_spu = i.id_spu
JOIN stab_l1 z ON z.Tipo_z IS NOT NULL AND ST_Intersects(z.geom, s.geom)
""",  # nosec B608 - only module constants are interpolated
        "param_labels_table": "tbl_tipo_par_p",
        "type_table": "tbl_tipo_ind_p",
        "survey_table": "indagini_puntuali",
    },
    ORIGIN_LINE: {
        "data_sql": """
SELECT i.id_sln, i.id_indln, p.tipo_parln,
       p.prof_top, p.prof_bot, p.spessore, p.quota_slm_top, p.quota_slm_bot,
       p.valore, NULL, p.attend_mis, p.note_par,
       NULL, NULL
FROM indagini_lineari i
JOIN parametri_lineari p ON p.id_indln = i.id_indln
WHERE TRIM(i.tipo_ind) = ?{extra}
ORDER BY i.id_sln, i.id_indln, p.tipo_parln, p.prof_top, p.prof_bot, p.id_parln
""",
        "param_filter_sql": " AND p.tipo_parln = ?",
        "survey_sql": """
SELECT i.id_sln, i.id_indln,
       s.ubicazione_prov, s.ubicazione_com, NULL,
       s.acoord_x, s.acoord_y, s.aquota,
       NULL, NULL, i.data_ind,
       i.note_indln, i.doc_ind
FROM indagini_lineari i
LEFT JOIN sito_lineare s ON s.id_sln = i.id_sln
WHERE TRIM(i.tipo_ind) = ?
ORDER BY i.id_sln, i.id_indln
""",
        "zones_sql": """
SELECT i.id_indln, z.pkuid, z.Tipo_z
FROM indagini_lineari i
JOIN sito_lineare s ON s.id_sln = i.id_sln
JOIN stab_l1 z ON z.Tipo_z IS NOT NULL AND ST_Intersects(z.geom, ST_Line_Interpolate_Point(s.geom, 0.5))
WHERE TRIM(i.tipo_ind) = ?
""",
        "zone_params_sql": """
SELECT DISTINCT p.pkuid, z.Tipo_z, TRIM(i.tipo_ind), i.id_indln, p.tipo_parln, p.prof_top, p.prof_bot, p.valore
FROM indagini_lineari i
JOIN parametri_lineari p ON p.id_indln = i.id_indln
JOIN sito_lineare s ON s.id_sln = i.id_sln
JOIN stab_l1 z ON z.Tipo_z IS NOT NULL AND ST_Intersects(z.geom, ST_Line_Interpolate_Point(s.geom, 0.5))
""",
        "param_labels_table": "tbl_tipo_par_l",
        "type_table": "tbl_tipo_ind_l",
        "survey_table": "indagini_lineari",
    },
}


class SurveyReportError(Exception):
    """A report cannot be created; `note` is the message for the user (formatted by texts.format_note)."""

    def __init__(self, note: Note):
        super().__init__(note.kind)
        self.note = note


def _text(value) -> str | None:
    """Stripped text; None when empty."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _id(value) -> str:
    return "" if value is None else str(value).strip()


def survey_type_counts(db: DatabaseManager) -> list[tuple[str, str, int]]:
    """(tipo_ind, description, number of surveys) of the survey types in the database, sorted by code."""
    counts: dict[str, int] = {}
    descriptions: dict[str, str] = {}
    for source in SOURCES.values():
        for code, n in db.execute_query(
            f"SELECT TRIM(tipo_ind), COUNT(*) FROM {source['survey_table']} "  # nosec B608
            "WHERE tipo_ind IS NOT NULL AND TRIM(tipo_ind) <> '' GROUP BY 1"
        ):
            counts[code] = counts.get(code, 0) + n
        for code, description in db.execute_query(f"SELECT cod, descrizione FROM {source['type_table']}"):  # nosec B608
            if code and _text(description):
                descriptions.setdefault(code.strip(), description.strip())
    return [(code, descriptions.get(code, ""), n) for code, n in sorted(counts.items())]


def _read_zones(
    db: DatabaseManager, survey_type: str
) -> tuple[dict[tuple[str, str], tuple[str, tuple[int, ...]]], list[tuple[str, str]]]:
    """{(origin, survey id): (zone, polygon ids)} from the intersection of the surveys with stab_l1 polygons,
    and the surveys on polygons with different Tipo_z: [(survey id, joined codes)]."""
    zones: dict[tuple[str, str], tuple[str, tuple[int, ...]]] = {}
    multi: list[tuple[str, str]] = []
    for origin, source in SOURCES.items():
        found: dict[str, tuple[set[str], set[int]]] = {}
        for survey_id, polygon, zone in db.execute_query(source["zones_sql"], (survey_type,)):
            code = _text(zone)
            if code is None:
                continue
            codes, polygons = found.setdefault(_id(survey_id), (set(), set()))
            codes.add(code)
            polygons.add(polygon)
        for survey_id, (codes, polygons) in found.items():
            ordered = sorted(codes, key=zone_sort_key)
            joined = ", ".join(ordered)
            zones[(origin, survey_id)] = (joined, tuple(sorted(polygons)))
            if len(ordered) > 1:
                multi.append((survey_id, joined))
    return zones, multi


def _read_zone_params(db: DatabaseManager) -> dict[str, list[ZoneParam]]:
    """Parameter values of every survey of the database, per Tipo_z of the stab_l1 polygons they fall in."""
    result: dict[str, list[ZoneParam]] = {}
    for origin, source in SOURCES.items():
        for _pk, zone, survey_type, survey_id, param, top, bottom, raw_value in db.execute_query(
            source["zone_params_sql"]
        ):
            code = _text(zone)
            if code is None or param in EXCLUDED_ZONE_PARAMS:
                continue
            value = parse_float(raw_value)
            if value is None or (value <= 0 and param in POSITIVE_PARAMS):
                continue  # zero = missing value for these quantities
            result.setdefault(code, []).append(
                ZoneParam(origin, survey_type, _id(survey_id), param, parse_float(top), parse_float(bottom), value)
            )
    return result


def _read_labels(db: DatabaseManager) -> tuple[dict, dict[str, str], dict[str, str]]:
    param_labels: dict[tuple[str, str], tuple[str, str]] = {}
    for origin, source in SOURCES.items():
        for code, description, unit in db.execute_query(
            f"SELECT cod, descrizione, unita_mis FROM {source['param_labels_table']}"  # nosec B608
        ):
            if code is not None:
                param_labels[(origin, code.strip())] = (_text(description) or "", _text(unit) or "")
    lithology = {
        code.strip(): _text(description) or ""
        for code, description in db.execute_query("SELECT cod, descrizione FROM tbl_tipo_gt")
        if code is not None
    }
    reliability = {
        code.strip(): _text(description) or ""
        for code, description in db.execute_query("SELECT cod, descrizione FROM tbl_attend_mis")
        if code is not None
    }
    return param_labels, lithology, reliability


def read_report_input(db: DatabaseManager, survey_type: str, param_filter: str | None = None) -> ReportInput:
    """Surveys, parameters, zones and lookups of a survey type (and, optionally, of one parameter)."""
    surveys_by_origin: dict[str, list[tuple]] = {}
    for origin, source in SOURCES.items():
        rows = db.execute_query(source["survey_sql"], (survey_type,))
        if rows:
            surveys_by_origin[origin] = rows
    if not surveys_by_origin:
        present = ", ".join(f"{code} ({n})" for code, _description, n in survey_type_counts(db)) or "-"
        raise SurveyReportError(Note("no_surveys", (survey_type, present)))

    zones, multi_zone = _read_zones(db, survey_type)

    surveys: list[Survey] = []
    params: list[ParamRow] = []
    n_outside = 0
    for origin, rows in surveys_by_origin.items():
        for (
            site_id,
            survey_id,
            prov,
            comune,
            address,
            x,
            y,
            elevation,
            top,
            bottom,
            date,
            notes,
            doc,
        ) in rows:
            zone, polygons = zones.get((origin, _id(survey_id)), (NO_ZONE, ()))
            if zone == NO_ZONE:
                n_outside += 1
            surveys.append(
                Survey(
                    origin=origin,
                    site_id=_id(site_id),
                    survey_id=_id(survey_id),
                    prov=_text(prov),
                    comune=_text(comune),
                    address=_text(address),
                    x=parse_float(x),
                    y=parse_float(y),
                    elevation=parse_float(elevation),
                    top=parse_float(top),
                    bottom=parse_float(bottom),
                    date=date,
                    notes=_text(notes),
                    doc=_text(doc),
                    zone=zone,
                    zone_polygons=polygons,
                )
            )
        source = SOURCES[origin]
        sql = source["data_sql"].format(extra=source["param_filter_sql"] if param_filter else "")
        args = (survey_type,) + ((param_filter,) if param_filter else ())
        for (
            site_id,
            survey_id,
            param,
            top,
            bottom,
            thickness,
            elev_top,
            elev_bot,
            value,
            support_value,
            reliability,
            notes,
            survey_bottom,
            site_elevation,
        ) in db.execute_query(sql, args):
            params.append(
                ParamRow(
                    origin=origin,
                    site_id=_id(site_id),
                    survey_id=_id(survey_id),
                    param=_id(param),
                    top=top,
                    bottom=bottom,
                    thickness=thickness,
                    elev_top=elev_top,
                    elev_bot=elev_bot,
                    value=value,
                    support_value=support_value,
                    reliability=_text(reliability),
                    notes=_text(notes),
                    site_elevation=site_elevation,
                    survey_bottom=survey_bottom,
                )
            )

    param_labels, lithology, reliability_labels = _read_labels(db)
    return ReportInput(
        survey_type=survey_type,
        param_filter=param_filter,
        surveys=surveys,
        params=params,
        param_labels=param_labels,
        lithology_labels=lithology,
        reliability_labels=reliability_labels,
        zone_params=_read_zone_params(db) if survey_type == ZONE_SURVEY_TYPE else None,
        n_outside=n_outside,
        multi_zone=multi_zone,
    )
