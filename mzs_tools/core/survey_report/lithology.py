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

"""Lithology colours and hatch patterns of the survey report, and colours of the Tipo_z codes of stab_l1.

Pure Python: no qgis or Qt imports. The hatch tiles are PNG files in resources/img/lithology_patterns.
"""

from pathlib import Path

# background colours (under the hatch pattern) of the lithology categories
COLOR_BEDROCK = "7EC8F0"  # bedrock, also LP and fractured/weathered bedrock: light blue
COLOR_SAND = "FFE95C"  # sands: yellow
COLOR_GRAVEL = "A8E6A1"  # gravels: light green
COLOR_SILT_CLAY = "C8A27C"  # silts and clays: light brown
COLOR_COVER_ROCK = "CDB4E6"  # lithoid cover (LC): light purple
COLOR_PEAT = "8B5E3C"  # peat: brown
COLOR_UNKNOWN = "D9D9D9"  # every other code: light grey
BEDROCK_CODES = frozenset({"LP", "GR", "CO", "AL", "IS", "LPS", "GRS", "COS", "ALS", "ISS"})

# pattern id of the lithologies drawn with the background colour only
SOLID = "SOLID"

# size (w, h) of each hatch tile in drawing units
PATTERN_TILES: dict[str, tuple[float, float]] = {
    "GR": (65.67, 65.67),
    "AL": (54.12, 54.12),
    "CO": (53.58, 53.58),
    "IS": (28.8, 28.8),
    "RI": (15.99, 11.97),
    "GW": (54.12, 54.12),
    "GP": (54.12, 54.13),
    "GM": (54.12, 54.13),
    "GC": (54.12, 54.12),
    "SC": (9.28, 9.28),
    "SW": (11.35, 8.52),
    "SP": (49.68, 49.68),
    "SM": (49.68, 49.68),
    "OL": (23.12, 23.12),
    "OH": (23.13, 23.12),
    "MH": (74.5, 74.5),
    "ML": (72.0, 72.0),
    "CL": (9.28, 9.28),
    "CH": (8.09, 8.09),
    "PT": (11.35, 8.52),
    "LC": (28.8, 28.8),
    "CVT": (28.8, 28.8),
}

PATTERNS_DIR = Path(__file__).resolve().parents[2] / "resources" / "img" / "lithology_patterns"

_PATTERN_FAMILIES = {
    "GR": ("GR", "GRS", "SFGR", "SFGRS"),
    "AL": ("AL", "ALS", "SFAL", "SFALS"),
    "CO": ("CO", "COS", "SFCO", "SFCOS"),
    "IS": ("IS", "ISS", "SFIS", "SFISS"),
    SOLID: ("LP", "LPS", "SFLP", "SFLPS", "SF"),
    "RI": ("RI",),
    "CVT": ("CVT",),
}
PATTERN_BY_CODE: dict[str, str] = {code: pid for pid, codes in _PATTERN_FAMILIES.items() for code in codes}
PATTERN_BY_CODE.update(
    {
        code: code
        for code in ("GW", "GP", "GM", "GC", "SC", "SW", "SP", "SM", "OL", "OH", "MH", "ML", "CL", "CH", "PT", "LC")
    }
)

_SANDS = frozenset({"SW", "SP", "SM", "SC"})
_GRAVELS = frozenset({"GW", "GP", "GM", "GC"})
_SILTS_CLAYS = frozenset({"ML", "MH", "CL", "CH", "OL", "OH"})


def _normalize(code: str | None) -> str:
    return (code or "").strip().upper()


def is_bedrock(code: str | None) -> bool:
    """True for the bedrock codes, fractured/weathered ones (SF...) included."""
    code = _normalize(code)
    return code in BEDROCK_CODES or code.startswith("SF")


def lithology_color(code: str | None) -> str:
    """Background colour (hex RGB without '#') of a lithology code, by category."""
    code = _normalize(code)
    if code in BEDROCK_CODES or code.startswith("SF"):
        return COLOR_BEDROCK
    if code in _SANDS:
        return COLOR_SAND
    if code in _GRAVELS:
        return COLOR_GRAVEL
    if code in _SILTS_CLAYS:
        return COLOR_SILT_CLAY
    if code == "LC":
        return COLOR_COVER_ROCK
    if code == "PT":
        return COLOR_PEAT
    return COLOR_UNKNOWN


def pattern_id(code: str | None) -> str | None:
    """Hatch pattern id of a lithology code (SOLID: colour only), or None if the code has no pattern."""
    return PATTERN_BY_CODE.get(_normalize(code))


def pattern_path(pid: str) -> Path:
    """PNG tile of a hatch pattern."""
    return PATTERNS_DIR / f"{pid}.png"


# Tipo_z colours (hex RGB) of the stab_l1 .qml style: bedrock (1011-1042) and stable zones prone to
# amplification (2001-2099; 2099 has the colour of its hatch)
ZONE_COLORS = {
    "1011": "82E3FF", "1012": "82E3FF", "1021": "52A8FF", "1022": "52A8FF", "1031": "0069DB", "1032": "0069DB",
    "1041": "0019C4", "1042": "0019C4", "2001": "D1FFDB", "2002": "91FF66", "2003": "2BB900", "2004": "006600",
    "2005": "F0FF70", "2006": "FFFF7D", "2007": "FFED7D", "2008": "FFE34F", "2009": "FFE9BF", "2010": "FCD6A6",
    "2011": "F7BA73", "2012": "E88C26", "2013": "B8CF5C", "2014": "BDB875", "2015": "A3964A", "2016": "9E694A",
    "2017": "E8A648", "2018": "D7A14A", "2019": "C69C4C", "2020": "B29EAB", "2021": "AA91A0", "2022": "B0859C",
    "2023": "B0848F", "2024": "80B280", "2025": "95DC80", "2026": "CEB4A4", "2027": "BEB297", "2028": "848F85",
    "2029": "F4C692", "2030": "BAAD60", "2031": "CCB660", "2032": "BDB875", "2033": "9B945E", "2034": "106171",
    "2035": "097965", "2036": "28806E", "2037": "387252", "2038": "546A52", "2039": "545C51", "2040": "DBA0C8",
    "2041": "B485BB", "2042": "C4509E", "2043": "E24098", "2044": "CA2991", "2045": "ED2072", "2046": "EC3936",
    "2047": "F2623B", "2099": "FF4019",
}  # fmt: skip
ZONE_COLOR_UNKNOWN = "D9D9D9"  # Tipo_z missing from the style (n.d., several codes...)
# Tipo_z drawn in the style as a cross hatch on a white background
HATCHED_ZONES = frozenset({"2099"})


def zone_color(tz) -> str:
    """Colour of a Tipo_z in the stab_l1 style (light grey when not in the style)."""
    return ZONE_COLORS.get(str(tz).strip(), ZONE_COLOR_UNKNOWN)
