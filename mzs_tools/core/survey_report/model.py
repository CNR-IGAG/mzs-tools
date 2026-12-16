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

"""Pure model of the survey report: tables, chart data, identical columns, one SMS per Tipo_z,
parameters per stratum and Vs profiles with Vs,eq and the NTC 2018 subsoil category.

This module must not import qgis or Qt, so that it can be unit-tested without a QGIS environment.
It produces no user text: messages are Note objects, translated by texts.py.
"""

import math
from dataclasses import dataclass, field

from ...gui.survey_dashboard.log_model import parse_float
from .lithology import HATCHED_ZONES, is_bedrock, pattern_id, zone_color

TOL = 0.001  # m: tolerance of the continuity checks between consecutive layers
IDENTICAL_TOL_MAX = 5.0  # m: maximum tolerance for identical columns
IDENTICAL_TOL_ZERO = 0.005  # m: with tolerance 0 the columns are "equal" within 5 mm (numerical noise)

# parameters describing a continuous model in depth (gaps and overlaps between consecutive layers are checked)
CONTINUOUS_PARAMS = frozenset({"L", "VS", "VP"})
LITHOLOGY_PARAM = "L"  # stratum lithology, drawn as a stratigraphic column
ZONE_SURVEY_TYPE = "SMS"  # tipo_ind whose charts are labelled with the Tipo_z of stab_l1
NO_ZONE = "n.d."

# parameters per stratum
EXCLUDED_ZONE_PARAMS = ("L",)  # stratum lithology: already in the columns
POSITIVE_PARAMS = ("VS", "VP", "FR", "G")  # quantities that must be > 0 (0 = missing value)
HARMONIC_PARAMS = ("VS", "VP")  # velocities: the harmonic mean is reported too

# Vs profiles and NTC 2018 subsoil category (par. 3.2.2, tab. 3.2.II)
VS_H_REF = 30.0  # m: reference depth
VS_BEDROCK = 800.0  # m/s: Vs of the seismic bedrock

ORIGINS = ("puntuale", "lineare")


@dataclass(frozen=True)
class Note:
    """A message for the user: kind and arguments, formatted by texts.format_note."""

    kind: str
    args: tuple = ()


# -----------------------------------------------------------------------------
# input, filled by reader.py
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Survey:
    origin: str  # "puntuale" | "lineare"
    site_id: str
    survey_id: str
    prov: str | None
    comune: str | None
    address: str | None
    x: float | None
    y: float | None
    elevation: float | None
    top: float | None
    bottom: float | None
    date: str | None
    notes: str | None
    doc: str | None
    # None: zones not computed; "n.d.": outside every polygon; several codes joined by ", "
    zone: str | None = None
    zone_polygons: tuple[int, ...] = ()


@dataclass(frozen=True)
class ParamRow:
    origin: str
    site_id: str
    survey_id: str
    param: str
    top: object
    bottom: object
    thickness: object
    elev_top: object
    elev_bot: object
    value: object  # raw DB value
    support_value: object
    reliability: str | None
    notes: str | None
    site_elevation: object
    survey_bottom: object


@dataclass(frozen=True)
class ZoneParam:
    origin: str
    survey_type: str
    survey_id: str
    param: str
    top: float | None
    bottom: float | None
    value: float


@dataclass
class ReportInput:
    survey_type: str
    param_filter: str | None
    surveys: list[Survey]
    params: list[ParamRow]
    # (origin, code) -> (descrizione, unita_mis)
    param_labels: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    lithology_labels: dict[str, str] = field(default_factory=dict)
    reliability_labels: dict[str, str] = field(default_factory=dict)
    # Tipo_z -> parameter values of all the surveys in the stab_l1 polygons with that Tipo_z (SMS only)
    zone_params: dict[str, list[ZoneParam]] | None = None
    n_outside: int = 0
    multi_zone: list[tuple[str, str]] = field(default_factory=list)  # (survey_id, joined codes)


# -----------------------------------------------------------------------------
# chart items
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Segment:
    label: str
    thickness: float
    code: str | None
    gap: bool


@dataclass(frozen=True)
class ColumnLabel:
    zone: str
    survey_id: str
    color: str
    hatched: bool


@dataclass
class ColumnItem:
    survey_id: str
    depth: float
    segments: list[Segment]
    label: ColumnLabel | str


@dataclass
class ProfileItem:
    survey_id: str
    depth: float
    points: list[tuple[float, float] | None]  # (value, depth); None breaks the line
    label: ColumnLabel | str


@dataclass
class ValueItem:
    label: str
    value: float


@dataclass
class ChartGroup:
    origin: str
    param: str
    mode: str  # "lithology" | "profile" | "values" | "text"
    unit: str
    title_parts: tuple[str, str, str]  # (param, description, unit)
    items: list = field(default_factory=list)


@dataclass(frozen=True)
class LithologySequence:
    """Lithologies and depths of a column (gaps as Note("gap_m")), joined by " | " when formatted."""

    parts: tuple


@dataclass(frozen=True)
class StratColumn:
    """A lithology column compared by find_identical_columns."""

    origin: str
    site_id: str
    survey_id: str
    zone: str | None
    depth: float
    codes: tuple[str, ...]  # lithology sequence, gaps included ("gap")
    limits: tuple[float, ...]  # cumulative depths of the segment bases
    n_strata: int
    sequence: LithologySequence


@dataclass
class SmsZoneRow:
    zone: str
    n_in_zone: int
    polygons: str | None
    n_in_polygon: int | None
    origin: str
    site_id: str | None
    survey_id: str
    depth: float | None
    status: str  # "outside" | "boundary" | "unique" | "keep" | "excess"
    note: Note | None


@dataclass(frozen=True)
class VsEq:
    h: float
    vs_eq: float | None
    h_bed: float | None
    data_depth: float
    provisional: bool
    gaps: tuple[tuple[float, float], ...]


@dataclass
class VsRow:
    zone: str
    survey_id: str | None
    survey_type: str | None
    kind: str  # "layer" | "survey" | "zone"
    top: float | None = None
    bottom: float | None = None
    thickness: float | None = None
    vs: float | None = None
    h_over_vs: float | None = None
    h_used: float | None = None
    vs_eq: float | None = None
    category: str | None = None
    discordant: tuple[str, ...] = ()
    missing: bool = False
    notes: tuple[Note, ...] = ()


@dataclass
class ReportData:
    data_rows: list[list]
    summary_rows: list[list]
    charts: list[ChartGroup]
    legend_rows: list[list]
    n_anomalies: int
    params_without_chart: list[str]
    with_zone: bool
    identical_rows: list[list] | None
    n_identical_groups: int
    identical_tolerance: float
    sms_rows: list[SmsZoneRow] | None = None
    n_zones_with_excess: int = 0
    n_excess: int = 0
    layer_param_rows: list[list] | None = None
    vs_rows: list[VsRow] | None = None
    n_vs_missing: int = 0


# -----------------------------------------------------------------------------
# helpers
# -----------------------------------------------------------------------------
def _date_only(value) -> str | None:
    """'2021-08-01 00:00:00' -> '2021-08-01'."""
    return str(value)[:10] if value else None


def zone_sort_key(tz) -> tuple:
    """Numeric Tipo_z first, in ascending order, then the others by text."""
    try:
        return (0, float(tz), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(tz))


def param_label(labels: dict[tuple[str, str], tuple[str, str]], origin: str, param: str) -> tuple[str, str]:
    """(description, unit) of a parameter code, looked up in its origin first."""
    for key in (origin, *ORIGINS):
        if (key, param) in labels:
            return labels[(key, param)]
    return ("", "")


def column_file_stem(zone) -> str:
    """File name (without suffix) of the drawing of the column of a Tipo_z."""
    return "sms_stratigrafia_mops_" + "".join(ch for ch in str(zone).strip() if ch.isalnum() or ch in "-_")


def nice_step(span: float, n: int = 5) -> float:
    """Round step (1, 2, 2.5, 5 x 10^k) for about n ticks over a span."""
    if span <= 0:
        return 1.0
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def ticks(vmin: float, vmax: float, n: int = 5) -> list[float]:
    step = nice_step(vmax - vmin, n)
    t = math.ceil(vmin / step - 1e-9) * step
    out = []
    while t <= vmax + 1e-9:
        out.append(round(t, 10))
        t += step
    return out


def format_value(v) -> str:
    """Cell value as text: integers without decimals, decimals with at most 3 digits."""
    if v is None:
        return ""
    if isinstance(v, float):
        if abs(v - round(v)) < 1e-9:
            return str(int(round(v)))
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


# -----------------------------------------------------------------------------
# classification and identical columns
# -----------------------------------------------------------------------------
def classify(rows: list[ParamRow]) -> dict[str, str]:
    """{parameter: chart mode} for the rows of one origin.

    lithology -> stratigraphic column   profile -> step profile (value/depth)
    values    -> bars per survey        text    -> table only
    """
    by_param: dict[str, list[ParamRow]] = {}
    for r in rows:
        by_param.setdefault(r.param, []).append(r)
    modes = {}
    for par, lst in by_param.items():
        if par == LITHOLOGY_PARAM:
            modes[par] = "lithology"
        elif all(parse_float(r.value) is not None for r in lst):
            with_depth = all(parse_float(r.top) is not None and parse_float(r.bottom) is not None for r in lst)
            modes[par] = "profile" if with_depth else "values"
        else:
            modes[par] = "text"
    return modes


def _limits(segments: list[Segment]) -> tuple[float, ...]:
    """Cumulative depths of the segment bases (gaps included)."""
    acc, limits = 0.0, []
    for s in segments:
        acc += s.thickness
        limits.append(acc)
    return tuple(limits)


def find_identical_columns(
    columns: list[StratColumn], with_zone: bool, tolerance: float = 0.0
) -> tuple[list[list] | None, int]:
    """Rows of the "identical columns" table and number of groups.

    Two columns are identical if they have the same lithology sequence (gaps included) and the depths of the
    contacts, bottom included, differ by at most `tolerance` m. Groups grow from a reference column (the first by
    id among the unassigned ones): every member is within `tolerance` of the reference.
    Returns (None, 0) without lithology columns; ([], 0) with columns but no group.
    """
    if not columns:
        return None, 0
    threshold = tolerance + IDENTICAL_TOL_ZERO
    by_codes: dict[tuple[str, ...], list[StratColumn]] = {}
    for c in columns:
        by_codes.setdefault(c.codes, []).append(c)
    groups: list[tuple[StratColumn, list[tuple[StratColumn, float]]]] = []
    for lst in by_codes.values():
        free = sorted(lst, key=lambda c: (c.origin, c.survey_id))
        while free:
            ref = free.pop(0)
            members, rest = [(ref, 0.0)], []
            for c in free:
                diff = max(abs(a - b) for a, b in zip(ref.limits, c.limits, strict=True))
                if diff <= threshold:
                    members.append((c, diff))
                else:
                    rest.append(c)
            free = rest
            if len(members) > 1:
                groups.append((ref, members))
    groups.sort(key=lambda g: (-len(g[1]), g[0].survey_id))
    rows = []
    for k, (_ref, members) in enumerate(groups, start=1):
        for c, diff in members:  # the reference is the first row of the group
            row: list = [f"C{k}", len(members), c.origin, c.site_id, c.survey_id]
            if with_zone:
                row.append(c.zone)
            row += [c.depth, c.n_strata, round(diff, 2), c.sequence]
            rows.append(row)
    return rows, len(groups)


# -----------------------------------------------------------------------------
# one SMS per Tipo_z
# -----------------------------------------------------------------------------
def sms_per_zone(
    surveys: list[Survey], bedrock: set[tuple[str, str]], depths: dict[tuple[str, str], float | None]
) -> tuple[list[SmsZoneRow], int, int]:
    """SMS surveys grouped by Tipo_z of stab_l1: only one SMS per Tipo_z is kept.

    In each group with several SMS the kept one intercepts the bedrock and, among those, is the deepest (then the
    first by origin and id); the others are in excess. Returns (rows, n_zones_with_excess, n_excess).
    """
    groups: dict[str, list[tuple[str, str]]] = {}
    polygons: dict[tuple[str, str], tuple[int, ...]] = {}
    sites: dict[tuple[str, str], str] = {}
    for s in surveys:
        key = (s.origin, s.survey_id)
        groups.setdefault(str(s.zone), []).append(key)
        polygons[key] = s.zone_polygons
        sites[key] = s.site_id
    by_polygon: dict[int, list[tuple[str, str]]] = {}
    for key, ids in polygons.items():
        for pid in ids:
            by_polygon.setdefault(pid, []).append(key)

    rows: list[SmsZoneRow] = []
    n_groups, n_excess = 0, 0
    for tz in sorted(groups, key=lambda t: (len(groups[t]) < 2, zone_sort_key(t))):
        members = sorted(groups[tz], key=lambda c: (c not in bedrock, -(depths.get(c) or 0.0), c[0], c[1]))
        special = tz == NO_ZONE or "," in tz
        if len(members) > 1 and not special:
            n_groups += 1
        for k, key in enumerate(members):
            pols = polygons.get(key, ())
            n_pol = len({c for pid in pols for c in by_polygon.get(pid, [])})
            note: Note | None
            if tz == NO_ZONE:
                status, note = "outside", Note("outside_stab")
            elif special:
                status, note = "boundary", Note("on_boundary")
            elif len(members) == 1:
                status, note = "unique", None
            elif k == 0:
                status = "keep"
                if members[0] in bedrock:
                    deepest = sum(1 for m in members if m in bedrock) > 1
                    note = Note("keep_bedrock_deepest" if deepest else "keep_bedrock")
                else:
                    note = Note("keep_deepest_no_bedrock")
            else:
                status, note = "excess", Note("same_zone_as", (members[0][1],))
                n_excess += 1
            rows.append(
                SmsZoneRow(
                    zone=tz,
                    n_in_zone=len(members),
                    polygons=", ".join(str(p) for p in pols) or None,
                    n_in_polygon=n_pol or None,
                    origin=key[0],
                    site_id=sites.get(key),
                    survey_id=key[1],
                    depth=depths.get(key),
                    status=status,
                    note=note,
                )
            )
    return rows, n_groups, n_excess


# -----------------------------------------------------------------------------
# parameters per stratum
# -----------------------------------------------------------------------------
def layer_stats(recs: list[ZoneParam], a: float | None, b: float | None, last: bool):
    """Statistics of the values falling in the stratum [a, b) (or without depth if a is None).

    Weight = length of the part of the interval inside the stratum; a point value (top = bottom) counts 1 if it
    falls in the stratum (at the bottom of the last stratum too when `last`).
    Returns (n, min, mean, max, harmonic mean, [(survey_type, survey_id)]) or None.
    """
    values: list[float] = []
    weights: list[float] = []
    surveys: set[tuple[str, str]] = set()
    for r in recs:
        if a is None or b is None:
            if r.top is None and r.bottom is None:
                values.append(r.value)
                weights.append(1.0)
                surveys.add((r.survey_type, r.survey_id))
            continue
        if r.top is None:
            continue
        top = r.top
        bot = r.bottom if r.bottom is not None else top
        if bot - top > 1e-9:
            overlap = min(bot, b) - max(top, a)
            if overlap > 1e-9:
                values.append(r.value)
                weights.append(overlap)
                surveys.add((r.survey_type, r.survey_id))
        elif a - 1e-9 <= top < b - 1e-9 or (last and abs(top - b) <= 1e-9):
            values.append(r.value)
            weights.append(1.0)
            surveys.add((r.survey_type, r.survey_id))
    if not values:
        return None
    sw = sum(weights)
    mean = sum(x * k for x, k in zip(values, weights, strict=True)) / sw
    harmonic = None
    if all(x > 0 for x in values):
        harmonic = sw / sum(k / x for x, k in zip(values, weights, strict=True))
    return len(values), min(values), mean, max(values), harmonic, sorted(surveys)


def layer_parameters(data: ReportInput, charts: list[ChartGroup]) -> list[list] | None:
    """Rows of "parameters per stratum": for each SMS column and stratum, the parameters of the surveys in the
    stab_l1 polygons with the same Tipo_z."""
    if data.zone_params is None:
        return None
    rows: list[list] = []
    for gr in charts:
        if gr.mode != "lithology":
            continue
        for it in gr.items:
            tz = it.label.zone if isinstance(it.label, ColumnLabel) else None
            recs = data.zone_params.get(str(tz).strip(), [])
            strata = []
            z = 0.0
            for s in it.segments:
                if not s.gap:
                    strata.append((s.code or s.label, z, z + s.thickness))
                z += s.thickness
            blocks: list[tuple[object, float | None, float | None, bool]] = [
                (c, a, b, k == len(strata) - 1) for k, (c, a, b) in enumerate(strata)
            ]
            blocks.append((Note("no_depth_block"), None, None, False))
            by_param: dict[tuple[str, str], list[ZoneParam]] = {}
            for r in recs:
                by_param.setdefault((r.origin, r.param), []).append(r)
            ordered = sorted(by_param.items(), key=lambda kv: (kv[0][1], kv[0][0]))
            for code, a, b, last in blocks:
                found = False
                for (origin, par), lst in ordered:
                    st = layer_stats(lst, a, b, last)
                    if st is None:
                        continue
                    found = True
                    n, vmin, mean, vmax, harmonic, inds = st
                    descr, unit = param_label(data.param_labels, origin, par)
                    rows.append(
                        [
                            tz,
                            it.survey_id,
                            code,
                            a,
                            b,
                            par,
                            descr or None,
                            unit or None,
                            n,
                            vmin,
                            mean,
                            vmax,
                            harmonic if par in HARMONIC_PARAMS else None,
                            len(inds),
                            "; ".join(f"{t}: {i}" for t, i in inds),
                        ]
                    )
                if not found and a is not None:
                    rows.append(
                        [tz, it.survey_id, code, a, b, Note("no_data"), None, None, 0, None, None, None, None, 0, None]
                    )
    return rows


# -----------------------------------------------------------------------------
# Vs profiles and NTC 2018 subsoil category
# -----------------------------------------------------------------------------
def ntc_category(vs_eq: float | None, h_bed: float | None) -> str | None:
    """NTC 2018 subsoil category (tab. 3.2.II) from Vs,eq and the bedrock depth (Vs >= 800 m/s) when within 30 m.

    E: C or D subsoil with a thickness up to 30 m on the bedrock. None below 100 m/s (category not defined).
    """
    if vs_eq is None:
        return None
    if vs_eq > VS_BEDROCK:
        return "A"
    if vs_eq >= 360:
        return "B"
    if h_bed is not None and h_bed <= VS_H_REF:
        return "E"
    if vs_eq >= 180:
        return "C"
    if vs_eq >= 100:
        return "D"
    return None


def vs_eq(strata: list[tuple[float, float, float]]) -> VsEq | None:
    """Vs,eq (NTC 2018) of a sorted profile [(top, bottom, vs)].

    H = depth of the bedrock (first stratum with Vs >= 800 m/s) if less than 30 m, otherwise 30 m.
    When the profile ends above H without bedrock the last stratum is extended (provisional value).
    """
    if not strata:
        return None
    h_bed = next((t for t, _b, v in strata if v >= VS_BEDROCK), None)
    h = min(VS_H_REF, h_bed) if h_bed is not None else VS_H_REF
    end = max(b for _, b, _ in strata)
    gaps, prev = [], 0.0
    for t, b, _v in strata:
        if t - prev > 0.05:
            gaps.append((prev, t))
        prev = max(prev, b)
    travel = 0.0
    for t, b, v in strata:
        a, c = max(t, 0.0), min(b, h)
        if c > a:
            travel += (c - a) / v
    provisional = end < h - 1e-6
    if provisional:  # last stratum extended down to H
        travel += (h - end) / strata[-1][2]
    if h <= 0:  # outcropping bedrock: Vs of the first stratum
        return VsEq(0.0, strata[0][2], 0.0, end, False, tuple(gaps))
    return VsEq(
        h=h,
        vs_eq=h / travel if travel > 0 else None,
        h_bed=h_bed if h_bed is not None and h_bed <= VS_H_REF else None,
        data_depth=end,
        provisional=provisional,
        gaps=tuple(gaps),
    )


def vs_profiles(data: ReportInput, charts: list[ChartGroup]) -> tuple[list[VsRow], int] | None:
    """For each Tipo_z of the SMS columns: the Vs profiles of the surveys in its stab_l1 polygons (MASW,
    ESAC/SPAC, DH...), their Vs,eq and NTC 2018 category; Tipo_z without Vs profiles are reported as missing."""
    if data.zone_params is None:
        return None
    zones: list[str] = []
    for gr in charts:
        if gr.mode == "lithology":
            for it in gr.items:
                if isinstance(it.label, ColumnLabel) and it.label.zone not in zones:
                    zones.append(it.label.zone)
    rows: list[VsRow] = []
    n_missing = 0
    for tz in sorted(zones, key=zone_sort_key):
        recs = [
            r
            for r in data.zone_params.get(str(tz).strip(), [])
            if r.param == "VS" and r.top is not None and r.bottom is not None and r.bottom > r.top
        ]
        profiles: dict[tuple[str, str], list[tuple[float, float, float]]] = {}
        for r in recs:
            profiles.setdefault((r.survey_type, r.survey_id), []).append((r.top, r.bottom, r.value))  # type: ignore[arg-type]
        if not profiles:
            n_missing += 1
            rows.append(VsRow(tz, None, None, "zone", missing=True, notes=(Note("no_vs_profile"),)))
            continue
        values: list[float] = []
        categories: list[str | None] = []
        for (stype, sid), lst in sorted(profiles.items()):
            lst.sort()
            for t, b, v in lst:
                rows.append(
                    VsRow(tz, sid, stype, "layer", top=t, bottom=b, thickness=b - t, vs=v, h_over_vs=(b - t) / v)
                )
            res = vs_eq(lst)
            if res is None:
                continue
            notes: list[Note] = []
            if res.gaps:
                notes.append(Note("profile_gaps", (", ".join(f"{a:.1f}-{b:.1f} m" for a, b in res.gaps),)))
            if res.provisional:
                notes.append(Note("provisional_profile", (res.data_depth, res.h)))
            if res.h_bed is not None:
                notes.append(Note("bedrock_at", (res.h_bed,)))
            cat = ntc_category(res.vs_eq, res.h_bed)
            if res.vs_eq is not None and cat is None:
                notes.append(Note("vs_below_100"))
            rows.append(
                VsRow(tz, sid, stype, "survey", h_used=res.h, vs_eq=res.vs_eq, category=cat, notes=tuple(notes))
            )
            if res.vs_eq is not None:
                values.append(res.vs_eq)
                categories.append(cat)
        if values:
            notes = [Note("zone_summary", (len(values), min(values), max(values)))]
            distinct = set(categories)
            if len(distinct) > 1:
                rows.append(
                    VsRow(
                        tz,
                        None,
                        None,
                        "zone",
                        discordant=tuple(sorted(c or "-" for c in distinct)),
                        notes=(*notes, Note("discordant_categories")),
                    )
                )
            else:
                rows.append(
                    VsRow(
                        tz,
                        None,
                        None,
                        "zone",
                        vs_eq=sum(values) / len(values),
                        category=categories[0],
                        notes=tuple(notes),
                    )
                )
    return rows, n_missing


# -----------------------------------------------------------------------------
# tables and charts
# -----------------------------------------------------------------------------
def prepare(data: ReportInput, identical_tolerance: float = 0.0) -> ReportData:
    """Build the table rows, the consistency checks and the chart data."""
    lithology = data.lithology_labels
    with_zone = bool(data.surveys) and all(s.zone is not None for s in data.surveys)
    zone_charts = with_zone and data.survey_type == ZONE_SURVEY_TYPE
    data_rows: list[list] = []
    summary_rows: list[list] = []
    columns: list[StratColumn] = []  # lithology columns, to find the identical ones
    groups: dict[tuple[str, str], ChartGroup] = {}
    lithology_codes: set[str] = set()
    n_anomalies = 0
    zone_depths: dict[tuple[str, str], float | None] = {}  # survey depth, to choose the SMS of a Tipo_z
    bedrock: set[tuple[str, str]] = set()

    for origin in ORIGINS:
        surveys = [s for s in data.surveys if s.origin == origin]
        if not surveys:
            continue
        rows = [r for r in data.params if r.origin == origin]
        modes = classify(rows)
        by_survey: dict[str, dict[str, list[ParamRow]]] = {}
        for r in rows:
            by_survey.setdefault(r.survey_id, {}).setdefault(r.param, []).append(r)
            if r.param == LITHOLOGY_PARAM and is_bedrock(str(r.value or "")):
                bedrock.add((origin, r.survey_id))

        for sv in surveys:
            anomalies: list[Note] = []
            blocks = by_survey.get(sv.survey_id, {})
            if not blocks and not data.param_filter:  # normal with a parameter filter
                anomalies.append(Note("no_parameters"))
            survey_depth = sv.bottom
            n_values = 0
            tz = sv.zone if with_zone else None
            in_charts = tz is not None and data.survey_type == ZONE_SURVEY_TYPE
            label: ColumnLabel | str = (
                ColumnLabel(str(tz), sv.survey_id, zone_color(tz), str(tz).strip() in HATCHED_ZONES)
                if in_charts
                else sv.survey_id
            )
            row_label = f"{sv.survey_id} - Tipo_z {tz}" if in_charts else sv.survey_id

            for par in sorted(blocks):
                lst = blocks[par]
                n_values += len(lst)
                mode = modes[par]
                descr, unit = param_label(data.param_labels, origin, par)
                gr = groups.setdefault((origin, par), ChartGroup(origin, par, mode, unit, (par, descr, unit)))
                continuous = par in CONTINUOUS_PARAMS
                prev_bot: float | None = None
                points_end: float | None = None
                segments: list[Segment] = []
                cursor = 0.0
                points: list[tuple[float, float] | None] = []

                for n, s in enumerate(lst, start=1):
                    top, bot = parse_float(s.top), parse_float(s.bottom)
                    thickness = parse_float(s.thickness)
                    if thickness is None and top is not None and bot is not None:
                        thickness = bot - top
                    notes: list[Note] = []
                    if mode in ("lithology", "profile") or top is not None or bot is not None:
                        if top is None or bot is None:
                            notes.append(Note("missing_depth"))
                        else:
                            if bot <= top:
                                notes.append(Note("bottom_not_below_top"))
                            if thickness is not None and abs((bot - top) - thickness) > TOL:
                                notes.append(Note("thickness_mismatch"))
                            if continuous:
                                if n == 1 and abs(top) > TOL:
                                    notes.append(Note("first_not_at_zero"))
                                if prev_bot is not None and top - prev_bot > TOL:
                                    notes.append(Note("gap_above", (top - prev_bot,)))
                                if prev_bot is not None and prev_bot - top > TOL:
                                    notes.append(Note("overlap_above", (prev_bot - top,)))
                            prev_bot = bot

                    value: object
                    if mode in ("profile", "values"):
                        value = parse_float(s.value)
                    else:
                        value = (str(s.value).strip() if s.value is not None else "") or None
                    code = value if mode == "lithology" else None

                    if mode == "lithology":
                        if code:
                            lithology_codes.add(code)  # type: ignore[arg-type]
                            if code not in lithology:
                                notes.append(Note("unknown_lithology"))
                        if top is not None and bot is not None and bot > top:
                            if top - cursor > TOL:
                                segments.append(Segment("gap", top - cursor, None, True))
                            start = max(top, cursor)
                            if bot > start:
                                segments.append(Segment(f"{code or '?'} {top:g}-{bot:g} m", bot - start, code, False))  # type: ignore[arg-type]
                                cursor = bot
                    elif mode == "profile" and value is not None and top is not None and bot is not None and bot > top:
                        if points_end is not None and abs(top - points_end) > TOL:
                            points.append(None)  # break of the line
                        points.append((value, top))  # type: ignore[arg-type]
                        points.append((value, bot))  # type: ignore[arg-type]
                        points_end = bot
                    elif mode == "values" and value is not None:
                        gr.items.append(ValueItem(row_label, value))  # type: ignore[arg-type]

                    site_elev = parse_float(s.site_elevation)
                    elev_top, elev_bot = parse_float(s.elev_top), parse_float(s.elev_bot)
                    if elev_top is None and site_elev is not None and top is not None:
                        elev_top = site_elev - top
                    if elev_bot is None and site_elev is not None and bot is not None:
                        elev_bot = site_elev - bot
                    anomalies.extend(Note("param_issue", (par, n, note)) for note in notes)

                    data_rows.append(
                        [
                            origin,
                            sv.site_id,
                            sv.survey_id,
                            par,
                            descr or None,
                            unit or None,
                            n,
                            top,
                            bot,
                            thickness,
                            elev_top,
                            elev_bot,
                            value,
                            lithology.get(code) if code else None,  # type: ignore[arg-type]
                            s.support_value or None,
                            data.reliability_labels.get(s.reliability) if s.reliability else None,
                            s.notes or None,
                            tuple(notes) or None,
                        ]
                    )

                if mode == "lithology":
                    strata_bottom = parse_float(lst[-1].bottom)
                    if (
                        strata_bottom is not None
                        and survey_depth is not None
                        and abs(strata_bottom - survey_depth) > TOL
                    ):
                        anomalies.append(Note("bottom_mismatch", (strata_bottom, survey_depth)))
                    if segments:
                        depth = max(cursor, survey_depth or 0.0)
                        gr.items.append(ColumnItem(sv.survey_id, depth, segments, label))
                        columns.append(
                            StratColumn(
                                origin=origin,
                                site_id=sv.site_id,
                                survey_id=sv.survey_id,
                                zone=tz,
                                depth=depth,
                                codes=tuple(sg.code or "gap" for sg in segments),
                                limits=_limits(segments),
                                n_strata=sum(1 for sg in segments if not sg.gap),
                                sequence=LithologySequence(
                                    tuple(
                                        Note("gap_m", (round(sg.thickness, 2),)) if sg.gap else sg.label
                                        for sg in segments
                                    )
                                ),
                            )
                        )
                elif mode == "profile" and points:
                    depth = max(p[1] for p in points if p is not None)
                    gr.items.append(ProfileItem(sv.survey_id, depth, points, label))

            if with_zone:
                bottoms = [parse_float(r.bottom) for lst in blocks.values() for r in lst]
                zone_depths[(origin, sv.survey_id)] = (
                    max([survey_depth or 0.0] + [b for b in bottoms if b is not None]) or None
                )
            if anomalies:
                n_anomalies += 1
            summary = [
                origin,
                sv.site_id,
                sv.survey_id,
                sv.prov,
                sv.comune,
                sv.address,
                sv.x,
                sv.y,
                sv.elevation,
                sv.top,
                survey_depth,
                ", ".join(sorted(blocks)) or None,
                n_values,
                _date_only(sv.date),
                sv.notes or None,
                sv.doc or None,
                tuple(anomalies) or None,
            ]
            if with_zone:  # Tipo_z column right after the survey id
                summary.insert(3, tz)
            summary_rows.append(summary)

    identical_rows, n_identical = find_identical_columns(columns, with_zone, identical_tolerance)
    charts = [g for g in groups.values() if g.mode != "text" and g.items]
    if zone_charts:
        # columns in ascending numeric order of Tipo_z (then reading order: the sort is stable)
        for g in charts:
            if g.mode != "values":
                g.items.sort(key=_item_zone_key)
    without_chart = sorted({g.param for g in groups.values() if g.mode == "text" or not g.items})
    legend_rows = [[c, lithology.get(c), pattern_id(c)] for c in sorted(lithology_codes)]

    report = ReportData(
        data_rows=data_rows,
        summary_rows=summary_rows,
        charts=charts,
        legend_rows=legend_rows,
        n_anomalies=n_anomalies,
        params_without_chart=without_chart,
        with_zone=with_zone,
        identical_rows=identical_rows,
        n_identical_groups=n_identical,
        identical_tolerance=identical_tolerance,
    )
    if zone_charts:
        report.layer_param_rows = layer_parameters(data, charts)
        vs = vs_profiles(data, charts)
        if vs is not None:
            report.vs_rows, report.n_vs_missing = vs
        report.sms_rows, report.n_zones_with_excess, report.n_excess = sms_per_zone(data.surveys, bedrock, zone_depths)
    return report


def _item_zone_key(item: ColumnItem | ProfileItem) -> tuple[int, float]:
    zone = item.label.zone if isinstance(item.label, ColumnLabel) else None
    try:
        return (0, float(zone))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return (1, 0.0)


def columns_to_draw(
    report: ReportData, common_scale: bool = False
) -> tuple[list[tuple[str, ColumnItem, float | None]], list[tuple[str, str]]]:
    """Columns to draw, one SMS per Tipo_z (the kept one): [(Tipo_z, item, axis max)] and the skipped
    (survey_id, Tipo_z) pairs with a non-unique Tipo_z."""
    kept = None
    if report.sms_rows:
        kept = {r.survey_id for r in report.sms_rows if r.status in ("keep", "unique")}
    out: list[tuple[str, ColumnItem, float | None]] = []
    skipped: list[tuple[str, str]] = []
    seen: set[str] = set()
    for gr in report.charts:
        if gr.mode != "lithology" or not gr.items:
            continue
        axis_max = max(it.depth for it in gr.items) if common_scale else None
        for it in gr.items:
            tz = it.label.zone.strip() if isinstance(it.label, ColumnLabel) else ""
            if kept is not None and it.survey_id not in kept:
                continue  # SMS in excess or without a unique Tipo_z
            if not tz or tz == NO_ZONE or "," in tz:
                skipped.append((it.survey_id, tz))
                continue
            stem = column_file_stem(tz)
            if stem in seen:
                continue  # one file per Tipo_z
            seen.add(stem)
            out.append((tz, it, axis_max))
    return out, skipped
