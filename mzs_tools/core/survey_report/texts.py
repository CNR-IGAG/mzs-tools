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

"""Translated user texts of the survey report: notes, table headers, titles.

Every string is a literal QCoreApplication.translate("SurveyReport", ...) call, so that pylupdate extracts it.
Texts are built at call time (never module constants), after the translator is installed.
"""

from qgis.PyQt.QtCore import QCoreApplication

from .lithology import SOLID
from .model import ChartGroup, LithologySequence, Note, SmsZoneRow, VsRow, format_value


def format_note(note: Note) -> str:
    """Translated text of a note."""
    # fmt: off
    # no trailing comma after the text in translate() calls: pylupdate5 does not extract it
    provisional_profile = QCoreApplication.translate(
        "SurveyReport",
        "MISSING DATA: profile down to {0:.1f} m (< H = {1:.0f} m), last stratum extended: provisional value"
    )
    # fmt: on
    templates = {
        # checks of the parameter rows
        "missing_depth": QCoreApplication.translate("SurveyReport", "missing depths"),
        "bottom_not_below_top": QCoreApplication.translate("SurveyReport", "bottom <= top"),
        "thickness_mismatch": QCoreApplication.translate("SurveyReport", "thickness inconsistent with top/bottom"),
        "first_not_at_zero": QCoreApplication.translate("SurveyReport", "the first layer does not start at 0"),
        "gap_above": QCoreApplication.translate("SurveyReport", "gap of {0:.2f} m from the layer above"),
        "overlap_above": QCoreApplication.translate("SurveyReport", "overlap of {0:.2f} m with the layer above"),
        "unknown_lithology": QCoreApplication.translate("SurveyReport", "lithology code not in the legend"),
        # checks of the surveys
        "no_parameters": QCoreApplication.translate("SurveyReport", "no parameters"),
        "param_issue": QCoreApplication.translate("SurveyReport", "{0} n.{1}: {2}"),
        "bottom_mismatch": QCoreApplication.translate(
            "SurveyReport", "bottom of the last stratum ({0:.2f} m) differs from the survey depth ({1:.2f} m)"
        ),
        # identical columns
        "gap_m": QCoreApplication.translate("SurveyReport", "gap {0:g} m"),
        # one SMS per Tipo_z
        "outside_stab": QCoreApplication.translate(
            "SurveyReport", "Survey outside stab_l1: Tipo_z cannot be assigned"
        ),
        "on_boundary": QCoreApplication.translate(
            "SurveyReport", "It falls on polygons with different Tipo_z: to be assigned manually"
        ),
        "keep_bedrock": QCoreApplication.translate("SurveyReport", "It intercepts the bedrock"),
        "keep_bedrock_deepest": QCoreApplication.translate(
            "SurveyReport", "It intercepts the bedrock; the deepest among those intercepting it"
        ),
        "keep_deepest_no_bedrock": QCoreApplication.translate(
            "SurveyReport", "No SMS of the Tipo_z intercepts the bedrock: the deepest"
        ),
        "same_zone_as": QCoreApplication.translate("SurveyReport", "Same Tipo_z as {0}"),
        # parameters per stratum
        "no_depth_block": QCoreApplication.translate("SurveyReport", "(without depth)"),
        "no_data": QCoreApplication.translate("SurveyReport", "no data"),
        # Vs profiles
        "no_vs_profile": QCoreApplication.translate(
            "SurveyReport", "No Vs profile (MASW, ESAC/SPAC...) in the stab_l1 polygons with this Tipo_z"
        ),
        "profile_gaps": QCoreApplication.translate("SurveyReport", "gaps in the profile: {0}"),
        "provisional_profile": provisional_profile,
        "bedrock_at": QCoreApplication.translate("SurveyReport", "bedrock (Vs >= 800 m/s) at {0:.1f} m"),
        "vs_below_100": QCoreApplication.translate(
            "SurveyReport", "Vs,eq < 100 m/s: category not defined, check for S1/S2 subsoils"
        ),
        "zone_summary": QCoreApplication.translate("SurveyReport", "{0} surveys; Vs,eq {1:.0f}-{2:.0f} m/s"),
        "discordant_categories": QCoreApplication.translate(
            "SurveyReport", "different categories among the surveys of the Tipo_z: to be checked"
        ),
        # errors
        "no_surveys": QCoreApplication.translate(
            "SurveyReport", "No survey with tipo_ind = '{0}' in the database. Types present: {1}"
        ),
    }
    args = tuple(format_note(a) if isinstance(a, Note) else a for a in note.args)
    template = templates.get(note.kind)
    if template is None:
        return " ".join([note.kind, *(str(a) for a in args)])
    return template.format(*args)


def format_cell(value) -> str:
    """Text of a table cell."""
    if value is None:
        return ""
    if isinstance(value, Note):
        return format_note(value)
    if isinstance(value, LithologySequence):
        return " | ".join(format_note(p) if isinstance(p, Note) else str(p) for p in value.parts)
    if isinstance(value, (list, tuple)):
        return "; ".join(format_cell(v) for v in value)
    return format_value(value)


# -----------------------------------------------------------------------------
# table headers
# -----------------------------------------------------------------------------
def zone_header() -> str:
    return QCoreApplication.translate("SurveyReport", "Tipo_z (stab_l1)")


def data_headers() -> list[str]:
    return [
        QCoreApplication.translate("SurveyReport", "Origin"),
        QCoreApplication.translate("SurveyReport", "Site ID"),
        QCoreApplication.translate("SurveyReport", "Survey ID"),
        QCoreApplication.translate("SurveyReport", "Parameter"),
        QCoreApplication.translate("SurveyReport", "Parameter description"),
        QCoreApplication.translate("SurveyReport", "Unit"),
        QCoreApplication.translate("SurveyReport", "N."),
        QCoreApplication.translate("SurveyReport", "Top depth (m)"),
        QCoreApplication.translate("SurveyReport", "Bottom depth (m)"),
        QCoreApplication.translate("SurveyReport", "Thickness (m)"),
        QCoreApplication.translate("SurveyReport", "Top elevation (m a.s.l.)"),
        QCoreApplication.translate("SurveyReport", "Bottom elevation (m a.s.l.)"),
        QCoreApplication.translate("SurveyReport", "Value"),
        QCoreApplication.translate("SurveyReport", "Value description"),
        QCoreApplication.translate("SurveyReport", "Support value"),
        QCoreApplication.translate("SurveyReport", "Reliability"),
        QCoreApplication.translate("SurveyReport", "Notes"),
        QCoreApplication.translate("SurveyReport", "Checks"),
    ]


def summary_headers(with_zone: bool) -> list[str]:
    headers = [
        QCoreApplication.translate("SurveyReport", "Origin"),
        QCoreApplication.translate("SurveyReport", "Site ID"),
        QCoreApplication.translate("SurveyReport", "Survey ID"),
        QCoreApplication.translate("SurveyReport", "Prov."),
        QCoreApplication.translate("SurveyReport", "Municipality"),
        QCoreApplication.translate("SurveyReport", "Address"),
        QCoreApplication.translate("SurveyReport", "X coord."),
        QCoreApplication.translate("SurveyReport", "Y coord."),
        QCoreApplication.translate("SurveyReport", "Ground elevation (m a.s.l.)"),
        QCoreApplication.translate("SurveyReport", "Depth from (m)"),
        QCoreApplication.translate("SurveyReport", "Depth to (m)"),
        QCoreApplication.translate("SurveyReport", "Parameters"),
        QCoreApplication.translate("SurveyReport", "N. values"),
        QCoreApplication.translate("SurveyReport", "Date"),
        QCoreApplication.translate("SurveyReport", "Survey notes"),
        QCoreApplication.translate("SurveyReport", "Document"),
        QCoreApplication.translate("SurveyReport", "Checks"),
    ]
    if with_zone:
        headers.insert(3, zone_header())
    return headers


def identical_headers(with_zone: bool, tolerance: float) -> list[str]:
    headers = [
        QCoreApplication.translate("SurveyReport", "Group"),
        QCoreApplication.translate("SurveyReport", "N. surveys"),
        QCoreApplication.translate("SurveyReport", "Origin"),
        QCoreApplication.translate("SurveyReport", "Site ID"),
        QCoreApplication.translate("SurveyReport", "Survey ID"),
    ]
    if with_zone:
        headers.append(zone_header())
    return headers + [
        QCoreApplication.translate("SurveyReport", "Depth (m)"),
        QCoreApplication.translate("SurveyReport", "N. strata"),
        QCoreApplication.translate(
            "SurveyReport", "Max difference from the contacts of the reference (m) [tolerance {0:g} m]"
        ).format(tolerance),
        QCoreApplication.translate("SurveyReport", "Lithological sequence (lithology and depth)"),
    ]


def sms_zone_headers() -> list[str]:
    return [
        zone_header(),
        QCoreApplication.translate("SurveyReport", "N. SMS with this Tipo_z"),
        QCoreApplication.translate("SurveyReport", "stab_l1 polygon (ID)"),
        QCoreApplication.translate("SurveyReport", "N. SMS in the same polygon"),
        QCoreApplication.translate("SurveyReport", "Origin"),
        QCoreApplication.translate("SurveyReport", "Site ID"),
        QCoreApplication.translate("SurveyReport", "Survey ID"),
        QCoreApplication.translate("SurveyReport", "Depth (m)"),
        QCoreApplication.translate("SurveyReport", "Outcome"),
        QCoreApplication.translate("SurveyReport", "Note"),
    ]


def layer_param_headers() -> list[str]:
    return [
        "Tipo_z",
        "SMS",
        QCoreApplication.translate("SurveyReport", "Stratum (lithology)"),
        QCoreApplication.translate("SurveyReport", "From (m)"),
        QCoreApplication.translate("SurveyReport", "To (m)"),
        QCoreApplication.translate("SurveyReport", "Parameter"),
        QCoreApplication.translate("SurveyReport", "Description"),
        QCoreApplication.translate("SurveyReport", "Unit"),
        QCoreApplication.translate("SurveyReport", "N. values"),
        QCoreApplication.translate("SurveyReport", "Min"),
        QCoreApplication.translate("SurveyReport", "Mean"),
        QCoreApplication.translate("SurveyReport", "Max"),
        QCoreApplication.translate("SurveyReport", "Harmonic mean"),
        QCoreApplication.translate("SurveyReport", "N. surveys"),
        QCoreApplication.translate("SurveyReport", "Surveys (type: ID)"),
    ]


def vs_headers() -> list[str]:
    return [
        "Tipo_z",
        QCoreApplication.translate("SurveyReport", "Survey"),
        QCoreApplication.translate("SurveyReport", "Survey type"),
        QCoreApplication.translate("SurveyReport", "Row"),
        QCoreApplication.translate("SurveyReport", "From (m)"),
        QCoreApplication.translate("SurveyReport", "To (m)"),
        QCoreApplication.translate("SurveyReport", "Thickness (m)"),
        "Vs (m/s)",
        "h/Vs (s)",
        QCoreApplication.translate("SurveyReport", "H used (m)"),
        "Vs,eq (m/s)",
        QCoreApplication.translate("SurveyReport", "Category"),
        QCoreApplication.translate("SurveyReport", "Notes"),
    ]


def legend_headers() -> list[str]:
    return [
        QCoreApplication.translate("SurveyReport", "Code"),
        QCoreApplication.translate("SurveyReport", "Description"),
        QCoreApplication.translate("SurveyReport", "Colour and pattern"),
        QCoreApplication.translate("SurveyReport", "Pattern (palette)"),
    ]


# -----------------------------------------------------------------------------
# cell texts of typed rows
# -----------------------------------------------------------------------------
def status_text(status: str) -> str:
    texts = {
        "outside": QCoreApplication.translate("SurveyReport", "Outside polygons"),
        "boundary": QCoreApplication.translate("SurveyReport", "On boundary"),
        "unique": QCoreApplication.translate("SurveyReport", "Unique"),
        "keep": QCoreApplication.translate("SurveyReport", "To keep"),
        "excess": QCoreApplication.translate("SurveyReport", "In excess"),
    }
    return texts.get(status, status)


def vs_kind_text(kind: str) -> str:
    texts = {
        "layer": QCoreApplication.translate("SurveyReport", "Stratum"),
        "survey": QCoreApplication.translate("SurveyReport", "Survey summary", "Vs table: summary row of one survey"),
        "zone": QCoreApplication.translate("SurveyReport", "Tipo_z summary"),
    }
    return texts.get(kind, kind)


def category_text(row: VsRow) -> str:
    if row.missing:
        return QCoreApplication.translate("SurveyReport", "MISSING DATA")
    if row.discordant:
        return QCoreApplication.translate("SurveyReport", "Discordant: {0}").format(", ".join(row.discordant))
    return row.category or ""


def pattern_text(pid: str | None) -> str:
    if pid is None:
        return QCoreApplication.translate("SurveyReport", "none")
    if pid == SOLID:
        return QCoreApplication.translate("SurveyReport", "colour only (no pattern)")
    return QCoreApplication.translate("SurveyReport", "pattern {0}").format(pid)


def sms_row_cells(row: SmsZoneRow) -> list:
    return [
        row.zone,
        row.n_in_zone,
        row.polygons,
        row.n_in_polygon,
        row.origin,
        row.site_id,
        row.survey_id,
        row.depth,
        status_text(row.status),
        row.note,
    ]


def vs_row_cells(row: VsRow) -> list:
    return [
        row.zone,
        row.survey_id,
        row.survey_type,
        vs_kind_text(row.kind),
        row.top,
        row.bottom,
        row.thickness,
        row.vs,
        row.h_over_vs,
        row.h_used,
        row.vs_eq,
        category_text(row),
        row.notes,
    ]


# -----------------------------------------------------------------------------
# titles and page texts
# -----------------------------------------------------------------------------
def chart_title(group: ChartGroup) -> str:
    param, descr, unit = group.title_parts
    title = param + (" - " + descr if descr else "") + (f" ({unit})" if unit else "")
    if group.origin == "lineare":
        title += " - " + QCoreApplication.translate("SurveyReport", "linear surveys")
    return title


def report_title(survey_type: str, param_filter: str | None, has_depth_charts: bool, common_scale: bool) -> str:
    title = QCoreApplication.translate("SurveyReport", "Survey report - tipo_ind = {0}").format(survey_type)
    if param_filter:
        title += " - " + QCoreApplication.translate("SurveyReport", "parameter {0}").format(param_filter)
    if has_depth_charts:
        title += " - " + QCoreApplication.translate("SurveyReport", "depths in m from ground level") + " - "
        title += (
            QCoreApplication.translate("SurveyReport", "same scale for all the charts of a parameter")
            if common_scale
            else QCoreApplication.translate("SurveyReport", "scale fitted to each chart")
        )
    return title


def depth_axis_label() -> str:
    return QCoreApplication.translate("SurveyReport", "Depth (m)")


def filter_placeholder() -> str:
    return QCoreApplication.translate("SurveyReport", "Filter rows...")


def section_titles() -> dict[str, str]:
    """Section titles by HTML anchor."""
    return {
        "summary": QCoreApplication.translate("SurveyReport", "Survey summary"),
        "identical": QCoreApplication.translate("SurveyReport", "Identical stratigraphic columns"),
        "sms-zone": QCoreApplication.translate("SurveyReport", "SMS per Tipo_z (one SMS per Tipo_z)"),
        "layer-params": QCoreApplication.translate(
            "SurveyReport", "Geotechnical and geophysical parameters per stratum"
        ),
        "vs-category": QCoreApplication.translate("SurveyReport", "Vs profiles and subsoil category (NTC 2018)"),
        "data": QCoreApplication.translate("SurveyReport", "Data"),
        "charts": QCoreApplication.translate("SurveyReport", "Charts"),
        "legend": QCoreApplication.translate("SurveyReport", "Lithology legend"),
    }


def nav_labels() -> dict[str, str]:
    """Short labels of the navigation links by HTML anchor."""
    return {
        "summary": QCoreApplication.translate("SurveyReport", "Survey summary"),
        "identical": QCoreApplication.translate("SurveyReport", "Identical columns"),
        "sms-zone": QCoreApplication.translate("SurveyReport", "SMS per Tipo_z"),
        "layer-params": QCoreApplication.translate("SurveyReport", "Parameters per stratum"),
        "vs-category": QCoreApplication.translate("SurveyReport", "Vs profiles and category"),
        "data": QCoreApplication.translate("SurveyReport", "Data"),
        "charts": QCoreApplication.translate("SurveyReport", "Charts"),
        "legend": QCoreApplication.translate("SurveyReport", "Lithology legend"),
    }


def report_subtitle(n_surveys: int, n_rows: int, n_anomalies: int) -> str:
    return QCoreApplication.translate(
        "SurveyReport", "{0} surveys, {1} data rows, {2} surveys with anomalies."
    ).format(n_surveys, n_rows, n_anomalies)


# fmt: off
# no trailing comma after the text in translate() calls: pylupdate5 does not extract it
def identical_subtitle(n_groups: int, tolerance: float) -> str:
    return QCoreApplication.translate(
        "SurveyReport",
        "{0} groups of columns with the same lithology sequence and contacts within {1:g} m from the reference "
        "of the group."
    ).format(n_groups, tolerance)
# fmt: on


def no_identical_text() -> str:
    return QCoreApplication.translate("SurveyReport", "No identical stratigraphic column.")


# fmt: off
def sms_zone_subtitle(n_zones_with_excess: int, n_excess: int) -> str:
    return QCoreApplication.translate(
        "SurveyReport",
        "{0} Tipo_z with several SMS; {1} surveys in excess. To keep: the SMS intercepting the bedrock and, "
        "among those, the deepest of the Tipo_z."
    ).format(n_zones_with_excess, n_excess)


def layer_params_subtitle() -> str:
    return QCoreApplication.translate(
        "SurveyReport",
        "For each column and stratum: parameters of all the surveys in the stab_l1 polygons with the same Tipo_z "
        "(mean weighted on the part of the interval inside the stratum; harmonic mean for velocities)."
    )


def vs_subtitle(n_missing: int) -> str:
    return QCoreApplication.translate(
        "SurveyReport",
        "Vs,eq = H / Σ(hi/Vsi), H = depth of the bedrock (Vs ≥ 800 m/s) if < 30 m, otherwise 30 m; depths from "
        "ground level. {0} Tipo_z without Vs profiles (in red)."
    ).format(n_missing)
# fmt: on
