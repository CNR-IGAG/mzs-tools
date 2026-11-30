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

"""Pure-Python model of a survey log (lithology strata, water table, depth profiles) and its consistency checks.

This module must not import qgis or Qt, so that it can be unit-tested without a QGIS environment.
"""

import math
from dataclasses import dataclass, field

LITHOLOGY_PARAM_TYPES = ("L", "LID")
WATER_TABLE_PARAM_TYPE = "SG"
DEPTH_EPS = 0.005
PROFILE_PRIORITY = ("VS", "VP", "PT", "SPT", "PTS", "PTM", "PTL", "DPT", "QC", "FS", "CU", "RHO", "G")
# parameter types whose valore is not a measure on a scale (CAM: sample id; PT: SPT hit count per increment):
# drawn as labelled depth markers
MARKER_PARAM_TYPES = ("CAM", "PT")
# laboratory grain size fractions (%), from coarse to fine: gravel, sand, silt, clay
GRAIN_SIZE_TYPES = ("GH", "SA", "LM", "AR")
# key of the grain size track in the profile list (not a parameter type)
GRAIN_SIZE_PROFILE = "__grain_size__"

# lithology colours from the CGT layout style ("Terreni di copertura" and "Substrato geologico")
COVER_FILLS = {
    "LC": "#bfbcff",
    "GW": "#adff69",
    "GP": "#adff69",
    "GM": "#adff69",
    "GC": "#adff69",
    "SW": "#ffe680",
    "SP": "#ffe680",
    "SM": "#ffe680",
    "SC": "#ffe680",
    "CL": "#d18236",
    "CH": "#d18236",
    "MH": "#d18236",
    "ML": "#d18236",
    "OL": "#d18236",
    "OH": "#d18236",
    "PT": "#9e8a7a",
}
SUBSTRATE_FILLS = {"AL": "#0019c4", "LP": "#82e3ff", "CO": "#0069db", "GR": "#52a8ff", "IS": "#cfe8ff"}

TICK_STEPS = (0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0)


@dataclass(frozen=True)
class Stratum:
    pkuid: int
    code: str | None
    top: float | None
    bot: float | None


@dataclass(frozen=True)
class ProfileSample:
    pkuid: int
    top: float
    bot: float | None
    value: float | None  # None for MARKER_PARAM_TYPES
    label: str | None = None  # valore as text for MARKER_PARAM_TYPES


@dataclass(frozen=True)
class LogIssue:
    kind: str
    severity: str  # "error" or "warning"
    pkuid: int | None = None
    depth: float | None = None


@dataclass(frozen=True)
class LithologyStyle:
    fill: str
    fractured: bool
    stratified: bool
    cross_hatch: str | None


@dataclass
class SurveyLogData:
    title: str
    survey_top: float | None
    survey_bot: float | None
    strata: list[Stratum]
    lithology_labels: dict[str, str]
    water_depths: list[float]
    profiles: dict[str, list[ProfileSample]]
    profile_units: dict[str, str]
    issues: list[LogIssue]
    highlight_pkuid: int | None = field(default=None)
    # id of the other survey of the same site the strata come from, when the survey has no own lithology
    strata_source: str | None = field(default=None)
    # laboratory grain size of the samples (GRAIN_SIZE_TYPES parameters), shown as the GRAIN_SIZE_PROFILE track
    grain_size: list["GrainSizeSample"] = field(default_factory=list)


@dataclass(frozen=True)
class GrainSizeSample:
    """Grain size fractions (% by GRAIN_SIZE_TYPES code) of one sample, i.e. of one depth interval."""

    top: float
    bot: float | None
    fractions: dict[str, float]
    pkuids: tuple[int, ...]


def parse_float(value) -> float | None:
    """Parse a number from an int/float or from a string accepting a decimal comma; None on failure."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", ".")
        if not text:
            return None
        try:
            result = float(text)
        except ValueError:
            return None
    else:
        return None
    return result if math.isfinite(result) else None


def lithology_style(code: str | None) -> LithologyStyle | None:
    """Return the drawing style of a lithology code, or None if the code is unknown."""
    if not code:
        return None
    if code == "RI":
        return LithologyStyle("#ffffff", False, False, "#9e8a7a")
    if code == "CVT":
        return LithologyStyle("#ffffff", False, False, None)
    if code in COVER_FILLS:
        return LithologyStyle(COVER_FILLS[code], False, False, None)
    fractured = code.startswith("SF") and len(code) > 2
    base = code[2:] if fractured else code
    stratified = base.endswith("S") and base[:-1] in SUBSTRATE_FILLS
    key = base[:-1] if stratified else base
    if key not in SUBSTRATE_FILLS:
        return None
    return LithologyStyle(SUBSTRATE_FILLS[key], fractured, stratified, None)


def check_strata(
    strata: list[Stratum],
    survey_top: float | None,
    survey_bot: float | None,
    known_codes: set[str],
    expects_strata: bool,
) -> list[LogIssue]:
    """Check the consistency of a lithology column."""
    if not strata:
        return [LogIssue("no_strata", "warning")] if expects_strata else []

    issues: list[LogIssue] = []
    valid: list[Stratum] = []
    for stratum in strata:
        if stratum.top is None or stratum.bot is None:
            issues.append(LogIssue("missing_depth", "error", stratum.pkuid))
            continue
        if stratum.top >= stratum.bot:
            issues.append(LogIssue("inverted_depth", "error", stratum.pkuid))
            continue
        if stratum.code is None or stratum.code not in known_codes:
            issues.append(LogIssue("unknown_lithology", "error", stratum.pkuid))
        valid.append(stratum)

    if not valid:
        return issues

    valid.sort(key=lambda s: (s.top, s.bot))
    expected_top = survey_top if survey_top is not None else 0.0
    if abs(valid[0].top - expected_top) > DEPTH_EPS:
        issues.append(LogIssue("top_mismatch", "warning", valid[0].pkuid, valid[0].top))

    for prev, cur in zip(valid, valid[1:], strict=False):
        if cur.top < prev.bot - DEPTH_EPS:
            issues.append(LogIssue("overlap", "error", cur.pkuid, cur.top))
        elif cur.top > prev.bot + DEPTH_EPS:
            issues.append(LogIssue("gap", "warning", prev.pkuid, prev.bot))

    if survey_bot is not None:
        max_bot = max(s.bot for s in valid)
        if max_bot > survey_bot + DEPTH_EPS:
            issues.append(LogIssue("beyond_bottom", "warning", depth=max_bot))
        elif max_bot < survey_bot - DEPTH_EPS:
            issues.append(LogIssue("short_of_bottom", "warning", depth=max_bot))
    return issues


def build_profile(rows: list[tuple[int, float | None, float | None, object]]) -> list[ProfileSample]:
    """Build the numeric depth profile from (pkuid, prof_top, prof_bot, valore) rows."""
    samples: list[ProfileSample] = []
    for pkuid, top, bot, valore in rows:
        value = parse_float(valore)
        if top is None or value is None:
            continue
        samples.append(ProfileSample(pkuid, top, bot if bot is not None and bot > top else None, value))
    samples.sort(key=lambda s: s.top)
    return samples


def build_markers(rows: list[tuple[int, float | None, float | None, object]]) -> list[ProfileSample]:
    """Build the depth markers of a MARKER_PARAM_TYPES parameter (valore is shown as a label, not on a scale)."""
    samples: list[ProfileSample] = []
    for pkuid, top, bot, valore in rows:
        if top is None:
            continue
        label = str(valore).strip() if valore is not None else ""
        samples.append(ProfileSample(pkuid, top, bot if bot is not None and bot > top else None, None, label or None))
    samples.sort(key=lambda s: s.top)
    return samples


def group_markers(samples: list[ProfileSample]) -> list[list[ProfileSample]]:
    """Group consecutive contiguous intervals (e.g. the 3 SPT increments), so they are drawn as one box."""
    groups: list[list[ProfileSample]] = []
    for sample in samples:
        last = groups[-1][-1] if groups else None
        if (
            last is not None
            and last.bot is not None
            and sample.bot is not None
            and abs(sample.top - last.bot) <= DEPTH_EPS
        ):
            groups[-1].append(sample)
        else:
            groups.append([sample])
    return groups


def build_grain_size(rows: list[tuple[str, int, float | None, float | None, object]]) -> list[GrainSizeSample]:
    """Build the grain size samples from (tipo_par, pkuid, prof_top, prof_bot, valore) rows.

    The fractions of a sample are the GRAIN_SIZE_TYPES parameters sharing the same depth interval."""
    by_interval: dict[tuple[float, float | None], tuple[dict[str, float], list[int]]] = {}
    for code, pkuid, top, bot, valore in rows:
        value = parse_float(valore)
        if code not in GRAIN_SIZE_TYPES or top is None or value is None:
            continue
        key = (round(top, 2), round(bot, 2) if bot is not None and bot > top else None)
        fractions, pkuids = by_interval.setdefault(key, ({}, []))
        fractions[code] = value
        pkuids.append(pkuid)
    samples = [
        GrainSizeSample(top, bot, fractions, tuple(pkuids)) for (top, bot), (fractions, pkuids) in by_interval.items()
    ]
    samples.sort(key=lambda s: s.top)
    return samples


def depth_range(data: SurveyLogData) -> tuple[float, float] | None:
    """Return the (0.0, bottom) depth range to draw, or None if there is nothing to draw."""
    depths: list[float] = []
    for stratum in data.strata:
        depths.extend(d for d in (stratum.top, stratum.bot) if d is not None)
    for samples in data.profiles.values():
        for sample in samples:
            depths.append(sample.top)
            if sample.bot is not None:
                depths.append(sample.bot)
    depths.extend(data.water_depths)
    if data.survey_bot is not None:
        depths.append(data.survey_bot)
    if not depths:
        return None
    bottom = max(depths)
    if bottom <= 0:
        return None
    return 0.0, bottom


def nice_tick_step(span: float) -> float:
    """Return the smallest 'nice' tick step giving at most 20 ticks over the span."""
    for step in TICK_STEPS:
        if span / step <= 20:
            return step
    return TICK_STEPS[-1]


def default_profile(types: list[str]) -> str | None:
    """Return the profile type to show by default."""
    for code in PROFILE_PRIORITY:
        if code in types:
            return code
    return sorted(types)[0] if types else None
