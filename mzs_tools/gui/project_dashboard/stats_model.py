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

"""Pure data model of the project dashboard (no qgis/Qt imports)."""

import math
from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["error", "warning", "info"]
Status = Literal["pass", "fail", "not_run"]

AMPLIFICATION_FIELDS = ("FA", "FV", "Ft", "FH0105", "FH0510", "FH0515", "FPGA", "FA0105", "FA0408", "FA0711")
NON_STANDARD_INSTAB_CODES = (3054, 3055, 3056, 3075, 3081, 3082, 3090, 3091, 3092)
NON_STANDARD_EL_CODES = (5401, 5411, 5431)
COVER_SOIL_CODES = (
    "RI",
    "GW",
    "GP",
    "GM",
    "GC",
    "SW",
    "SP",
    "SM",
    "SC",
    "OL",
    "OH",
    "MH",
    "ML",
    "CL",
    "CH",
    "PT",
    "LC",
)
CATEGORY_ORDER = ("stable", "amplification", "FR", "LQ", "FAC", "other", "unknown")
UNKNOWN_YEAR = "n.d."
SCORE_WEIGHTS = {"error": 3, "warning": 1}


@dataclass(frozen=True)
class CheckItem:
    label: str
    table: str | None = None
    pkuid: int | None = None


@dataclass(frozen=True)
class CheckDef:
    check_id: str
    category: str
    severity: Severity
    level: str
    title: str
    description: str
    reference: str
    geometric: bool = False


@dataclass(frozen=True)
class ZoneArea:
    table: str
    code: int | None
    count: int
    area: float


CriterionState = Literal["done", "missing", "not_run"]


@dataclass(frozen=True)
class Deliverable:
    """Progress of a deliverable: ``done`` of ``total`` evaluated criteria are met.

    ``criteria`` lists ``(key, state)`` pairs: a data key (e.g. ``"sites"``), ``"survey_checks"`` (all the survey
    error checks pass) or a check id. ``not_run`` criteria are not counted in ``total``.
    """

    key: str
    done: int
    total: int
    criteria: tuple[tuple[str, CriterionState], ...] = ()


@dataclass
class CheckResult:
    definition: CheckDef
    status: Status
    items: list[CheckItem] = field(default_factory=list)


@dataclass
class ProjectStats:
    # project info
    comuni: list[tuple[str, str, str, str]] = field(default_factory=list)
    project_version: str | None = None
    plugin_version: str = ""
    db_version: str | None = None
    last_update: str | None = None
    db_modified: str | None = None
    # counts and files
    table_counts: dict[str, int] = field(default_factory=dict)
    attachments: int = 0
    plot_pdfs: int = 0
    # surveys
    surveys_by_class: list[tuple[str, str, int]] = field(default_factory=list)
    surveys_by_type: list[tuple[str, str, int]] = field(default_factory=list)
    params_by_type: list[tuple[str, str, int]] = field(default_factory=list)
    surveys_by_year: list[tuple[str, int]] = field(default_factory=list)
    completeness: list[tuple[str, int, int]] = field(default_factory=list)
    # zones
    zones_l1: list[ZoneArea] = field(default_factory=list)
    zones_l23: list[ZoneArea] = field(default_factory=list)
    l23_levels: dict[int | None, int] = field(default_factory=dict)
    fa_values: list[float] = field(default_factory=list)
    comune_area: float = 0.0
    # metadata
    metadata: dict[str, str] = field(default_factory=dict)  # non-blank required fields of the metadati record
    metadata_filled: int = 0
    metadata_required: int = 0


def instab_base_code(code: int | None) -> int | None:
    if code is None:
        return None
    return code // 10000 if code >= 10000 else code


def instab_family(code: int | None) -> str:
    base = instab_base_code(code)
    if base is None:
        return "unknown"
    if base in (3001, 3002) or 3011 <= base <= 3045:
        return "FR"
    if 3050 <= base <= 3056:
        return "LQ"
    if 3060 <= base <= 3062 or base == 3075:
        return "FAC"
    if base in (3070, 3080, 3081, 3082) or 3090 <= base <= 3092:
        return "other"
    return "unknown"


def zone_category(table: str, code: int | None) -> str:
    if table.startswith("stab"):
        if code is None:
            return "unknown"
        if 1011 <= code <= 1042:
            return "stable"
        if 2001 <= code <= 2099:
            return "amplification"
        return "unknown"
    if table.startswith("instab"):
        return instab_family(code)
    return "unknown"


def category_areas(zones: list[ZoneArea]) -> list[tuple[str, float]]:
    totals = dict.fromkeys(CATEGORY_ORDER, 0.0)
    for zone in zones:
        totals[zone_category(zone.table, zone.code)] += zone.area
    return [(cat, area) for cat, area in totals.items() if area > 0]


def year_histogram(dates: list[str | None]) -> list[tuple[str, int]]:
    if not dates:
        return []
    counts: dict[int, int] = {}
    unknown = 0
    for d in dates:
        year = d[:4] if d else ""
        if len(year) == 4 and year.isdigit() and year != "1900":
            counts[int(year)] = counts.get(int(year), 0) + 1
        else:
            unknown += 1
    result = [(str(y), counts.get(y, 0)) for y in range(min(counts), max(counts) + 1)] if counts else []
    if unknown:
        result.append((UNKNOWN_YEAR, unknown))
    return result


def histogram_bins(
    values: list[float], start: float = 1.0, step: float = 0.1, n_bins: int = 15
) -> list[tuple[str, int]]:
    if not values:
        return []
    counts = [0] * (n_bins + 2)
    for v in values:
        index = math.floor((v - start) / step + 1e-9)
        if index < 0:
            counts[0] += 1
        elif index >= n_bins:
            counts[-1] += 1
        else:
            counts[index + 1] += 1
    labels = [f"<{start:.1f}"]
    labels += [f"{start + i * step:.1f}" for i in range(n_bins)]
    labels.append(f"≥{start + n_bins * step:.1f}")
    return list(zip(labels, counts, strict=True))


def top_n(rows: list[tuple[str, str, int]], n: int, other_label: str) -> list[tuple[str, str, int]]:
    result = list(rows[:n])
    rest = rows[n:]
    if rest:
        result.append(("", other_label, sum(r[2] for r in rest)))
    return result


def compliance_score(results: list[CheckResult]) -> int | None:
    passed = total = 0
    for r in results:
        weight = SCORE_WEIGHTS.get(r.definition.severity)
        if weight is None or r.status not in ("pass", "fail"):
            continue
        total += weight
        if r.status == "pass":
            passed += weight
    if total == 0:
        return None
    return round(100 * passed / total)


def severity_counts(results: list[CheckResult]) -> dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for r in results:
        if r.status == "fail":
            counts[r.definition.severity] += 1
    return counts


def compute_deliverables(stats: ProjectStats, results: list[CheckResult]) -> list[Deliverable]:
    by_id = {r.definition.check_id: r for r in results}

    def c(*tables: str) -> int:
        return sum(stats.table_counts.get(t, 0) for t in tables)

    def build(key: str, conditions: list[tuple[str, bool]], check_ids: list[str]) -> Deliverable:
        criteria: list[tuple[str, CriterionState]] = [(name, "done" if ok else "missing") for name, ok in conditions]
        for check_id in check_ids:
            result = by_id.get(check_id)
            if result is None:
                continue
            if result.status == "not_run":
                criteria.append((check_id, "not_run"))
            else:
                criteria.append((check_id, "done" if result.status == "pass" else "missing"))
        done = sum(state == "done" for _, state in criteria)
        total = sum(state != "not_run" for _, state in criteria)
        return Deliverable(key, done, total, tuple(criteria))

    survey_errors = [
        r
        for r in results
        if r.definition.category == "surveys" and r.definition.severity == "error" and r.status != "not_run"
    ]
    cdi = build(
        "cdi",
        [
            ("sites", c("sito_puntuale", "sito_lineare") > 0),
            ("surveys", c("indagini_puntuali", "indagini_lineari") > 0),
            ("params", c("parametri_puntuali", "parametri_lineari") > 0),
        ]
        + ([("survey_checks", all(r.status == "pass" for r in survey_errors))] if survey_errors else []),
        [],
    )
    cgt = build(
        "cgt",
        [
            ("geotec", c("geotec") > 0),
            ("cgt_elements", c("forme", "elineari", "epuntuali") > 0),
            ("geoidr", c("geoidr") > 0),
        ],
        ["CGT_CODES"],
    )
    mops = build(
        "mops",
        [("zones_l1", c("stab_l1", "instab_l1") > 0)],
        ["MS_TIPO_Z", "MS_TIPO_I", "GEO_SMS_ZONES", "GEO_OVERLAP_SELF"],
    )
    ms23_ids = ["MS23_REQUIRES_L1", "MS23_FA", "MS23_CAT"]
    if stats.l23_levels.get(3, 0) > 0:
        ms23_ids += ["MS3_FA_PERIODS", "MS3_SPECTRA"]
    ms23 = build("ms23", [("zones_l23", c("stab_l23", "instab_l23") > 0)], ms23_ids)
    metadata = Deliverable("metadata", stats.metadata_filled, stats.metadata_required)
    expected = 3 + (1 if c("stab_l23", "instab_l23") > 0 else 0)
    plots = Deliverable("plots", min(stats.plot_pdfs, expected), expected)
    return [cdi, cgt, mops, ms23, metadata, plots]
