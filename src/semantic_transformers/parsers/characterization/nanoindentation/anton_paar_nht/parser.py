"""
Anton Paar NHT nanoindentation file parser + semantic_transformers Parser implementations.

File format
-----------
Anton Paar NHT3 exports TXT files with European decimal notation (comma = decimal),
UTF-8 with Latin-1 fallback. This module reads the individual indent file: one
indentation per file (from the 'individual files/' folder).

Segment IDs in the time-series:
  0 = pre-contact (approach)
  1 = initiation
  2 = loading
  3 = hold / dwell at peak
  4 = unloading
  5 = retraction

Parser classes
--------------
AntonPaarNHTIndentParser
    Implements the semantic_transformers Parser protocol for ONE individual TXT file.
    Produces a ParseResult matching the characterization/nanoindentation/PMDCo simplified schema.
    Supply specimen_iri as an override to Transformer.run().
    The table is read by MappingParser with the built-in mapping profile
    nanoindentation/anton_paar_nht_en, which also describes the columns.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Union

from semantic_transformers.mapping_parser import MappingParser
from semantic_transformers.parser import ParseResult

# Built-in mapping profile for the load-displacement table of an individual
# indent file (profiles/nanoindentation/anton_paar_nht_en.yaml).
DEFAULT_PROFILE = "nanoindentation/anton_paar_nht_en"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class IndentationResult:
    index: int
    x_pos: float | None = None
    y_pos: float | None = None
    z_pos: float | None = None
    timestamp: datetime | None = None

    hit: float | None = None       # indentation hardness [GPa]
    eit: float | None = None       # indentation modulus EIT (ISO 14577) [GPa]
    e_star: float | None = None    # plane strain modulus E* = EIT / (1 - vs²) [GPa]
    er: float | None = None        # reduced modulus Er of the contact [GPa]
    hvit: float | None = None      # Vickers equivalent [HV]

    fmax: float | None = None      # max force [mN]
    hmax: float | None = None      # max depth [µm]
    stiffness: float | None = None # contact stiffness S [mN/µm]
    hc: float | None = None        # contact depth [µm]
    hr: float | None = None        # residual depth [µm]
    hp: float | None = None        # plastic depth [µm]
    ap: float | None = None        # projected contact area [µm²]

    welast: float | None = None    # elastic work [µJ]
    wplast: float | None = None    # plastic work [µJ]
    wtotal: float | None = None    # total work [µJ]
    nit: float | None = None       # elastic work ratio [%]
    rit: float | None = None       # reverse indentation ratio [%]

    m: float | None = None         # loading exponent
    epsilon: float | None = None   # geometry factor
    r2: float | None = None        # unloading fit R²

    units: dict[str, str] = field(default_factory=dict)  # field name -> unit as in the file
    warnings: list[str] = field(default_factory=list)


@dataclass
class NanoindentationSession:
    instrument_sn: str | None = None
    control_mode: str | None = None
    max_depth: float | None = None
    min_depth: float | None = None
    loading_rate: float | None = None
    hold_time: float | None = None
    acquisition_rate: float | None = None
    analysis_method: str | None = None
    unload_fit_range: str | None = None
    poisson_ratio: float | None = None
    date: str | None = None
    indentations: list[IndentationResult] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Low-level parsing helpers
# ---------------------------------------------------------------------------

def _parse_eu_float(s: str) -> float | None:
    s = s.strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")


_RE_KV = re.compile(
    r"^\s*"
    r"(?P<key>[A-Za-z][A-Za-z0-9_*/ ()²µ%]+?)\s*=\s*"
    r"(?P<value>-?[\d,\.]+)"
    r"(?:\s+(?P<unit>[^\n]+))?$"
)
_RE_XYZ      = re.compile(r"^\s*([XYZ]) position:\s*([\d,\.]+)\s*mm", re.IGNORECASE | re.MULTILINE)
_RE_DATETIME = re.compile(r"Date:\s*(\d{2}\.\d{2}\.\d{4})\s*\nTime:\s*(\d{2}:\d{2}:\d{2})")
_RE_SERIAL   = re.compile(r"NHT\s+S/N:\s*(\S+)")
_RE_ACQ_RATE = re.compile(r"Acquisition rate\s*:\s*([\d,\.]+)\s*\[Hz\]")
_RE_CONTROL  = re.compile(r"(Constant strain rate loading|Depth-controlled|Load-controlled|Oscillating)", re.IGNORECASE)
_RE_MAX_DEPTH    = re.compile(r"Max depth\s*:\s*([\d,\.]+)\s*\S*m", re.IGNORECASE)
_RE_MIN_DEPTH    = re.compile(r"Min depth\s*:\s*([\d,\.]+)\s*\S*m", re.IGNORECASE)
_RE_LOADING_RATE = re.compile(r"loading rate/load\s*:\s*([\d,\.]+)\s*1/s", re.IGNORECASE)
_RE_PAUSE    = re.compile(r"Pause\s*:\s*([\d,\.]+)\s*s")
_RE_METHOD   = re.compile(r"Method\s*:\s*(.+)")
_RE_UNLOAD_FIT = re.compile(r"Unload Fit\s*\[([^\]]+)\]")
_RE_WARNING  = re.compile(r"^\s*(hc out of|warning|caution|calibrat)", re.IGNORECASE)
_RE_POISSON  = re.compile(r"Poisson'?s ratio.*?=\s*([\d,\.]+)")
_RE_RIT      = re.compile(r"RIT\s+[\d,\.]+/[\d,\.]+/[\d,\.]+\s*=\s*(-?[\d,\.]+)")

_KEY_MAP = {
    "HIT": "hit", "EIT": "eit", "E*": "e_star", "Er": "er", "HVIT": "hvit",
    "Fmax": "fmax", "hmax": "hmax", "S": "stiffness", "hc": "hc", "hr": "hr",
    "hp": "hp", "Ap": "ap", "Welast": "welast", "Wplast": "wplast",
    "Wtotal": "wtotal", "nIT": "nit", "m": "m", "Epsilon": "epsilon", "R2": "r2",
}


def _search_float(pattern: re.Pattern, text: str) -> float | None:
    m = pattern.search(text)
    return _parse_eu_float(m.group(1)) if m else None


def _search_str(pattern: re.Pattern, text: str) -> str | None:
    m = pattern.search(text)
    return m.group(1).strip() if m else None


def _parse_settings(text: str) -> NanoindentationSession:
    """Read the instrument and test settings from the header block."""
    return NanoindentationSession(
        instrument_sn=_search_str(_RE_SERIAL, text),
        control_mode=_search_str(_RE_CONTROL, text),
        max_depth=_search_float(_RE_MAX_DEPTH, text),
        min_depth=_search_float(_RE_MIN_DEPTH, text),
        loading_rate=_search_float(_RE_LOADING_RATE, text),
        hold_time=_search_float(_RE_PAUSE, text),
        acquisition_rate=_search_float(_RE_ACQ_RATE, text),
        analysis_method=_search_str(_RE_METHOD, text),
        unload_fit_range=_search_str(_RE_UNLOAD_FIT, text),
        poisson_ratio=_search_float(_RE_POISSON, text),
    )


def _parse_individual_block(text: str, index: int) -> IndentationResult:
    """Read the stage position, time stamp, results and warnings of one indent."""
    result = IndentationResult(index=index)

    positions = {
        m.group(1).upper(): _parse_eu_float(m.group(2)) for m in _RE_XYZ.finditer(text)
    }
    result.x_pos = positions.get("X")
    result.y_pos = positions.get("Y")
    result.z_pos = positions.get("Z")

    m = _RE_DATETIME.search(text)
    if m:
        try:
            result.timestamp = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%d.%m.%Y %H:%M:%S")
        except ValueError:
            pass

    for line in text.splitlines():
        m = _RE_KV.match(line)
        if m:
            key = m.group("key").strip()
            if key in _KEY_MAP:
                setattr(result, _KEY_MAP[key], _parse_eu_float(m.group("value")))
                if m.group("unit"):
                    result.units[_KEY_MAP[key]] = m.group("unit").strip()

        rit_m = _RE_RIT.search(line)
        if rit_m:
            result.rit = _parse_eu_float(rit_m.group(1))

        if _RE_WARNING.match(line) and (w := line.strip()):
            result.warnings.append(w)

    return result


# ---------------------------------------------------------------------------
# Public parsing functions
# ---------------------------------------------------------------------------

def parse_individual_file(path: Path) -> tuple[NanoindentationSession, IndentationResult]:
    """Parse one individual indent file into its settings and its result."""
    text = _read_text(path)
    m = re.search(r"#\s*(\d+)\.TXT$", path.name, re.IGNORECASE)
    index = int(m.group(1)) if m else 1
    result = _parse_individual_block(text, index)
    session = _parse_settings(text)
    session.date = result.timestamp.date().isoformat() if result.timestamp else None
    session.indentations = [result]
    return session, result


# ---------------------------------------------------------------------------
# Parser protocol implementations
# ---------------------------------------------------------------------------

# Unit spellings in the export -> unit codes of characterization/nanoindentation/PMDCo.
_UNIT_CODES = {
    "GPa": "GPa", "MPa": "MPa", "mN": "mN", "um": "um", "nm": "nm",
    "um2": "um2", "nm2": "nm2", "mN/um": "mN/um", "uJ": "uJ", "nJ": "nJ",
    "%": "%", "-": "-", "s": "s", "Hz": "Hz", "1/s": "1/s",
}


def _unit_code(unit: str) -> str:
    """Normalise a unit as written in the export (µm², [mN/µm]) to a unit code.

    Units the schema does not know are returned as written, so that input
    validation reports them instead of the parser guessing.
    """
    u = unit.strip().strip("[]").strip()
    u = u.replace("µ", "u").replace("μ", "u").replace("²", "2").replace("^2", "2")
    return _UNIT_CODES.get(u, u)


def _result_entries(result: IndentationResult) -> list[dict]:
    """Results of one indent, named as in characterization/nanoindentation/PMDCo.

    Names follow ISO 14577. The unit is taken from the file; the unit given
    here is used only when the file has none.
    """
    rows: list[tuple[str, str, str]] = [
        ("Hardness HIT",                  "hit",       "GPa"),
        ("Indentation Modulus EIT",       "eit",       "GPa"),
        ("Plane Strain Modulus E*",       "e_star",    "GPa"),
        ("Reduced Modulus Er",            "er",        "GPa"),
        ("Vickers Equivalent HVIT",       "hvit",      "-"),
        ("Maximum Force Fmax",            "fmax",      "mN"),
        ("Maximum Depth hmax",            "hmax",      "um"),
        ("Contact Depth hc",              "hc",        "um"),
        ("Residual Depth hr",             "hr",        "um"),
        ("Plastic Depth hp",              "hp",        "um"),
        ("Contact Stiffness S",           "stiffness", "mN/um"),
        ("Projected Contact Area Ap",     "ap",        "um2"),
        ("Elastic Work Welast",           "welast",    "uJ"),
        ("Plastic Work Wplast",           "wplast",    "uJ"),
        ("Total Work Wtotal",             "wtotal",    "uJ"),
        ("Elastic Work Ratio nIT",        "nit",       "%"),
        ("Reverse Indentation Ratio RIT", "rit",       "%"),
        ("Loading Exponent m",            "m",         "-"),
        ("Geometry Factor Epsilon",       "epsilon",   "-"),
        ("Fit Quality R2",                "r2",        "-"),
    ]
    entries = []
    for name, attr, default_unit in rows:
        value = getattr(result, attr)
        if value is None:
            continue
        unit = _unit_code(result.units[attr]) if attr in result.units else default_unit
        entries.append({"name": name, "value": value, "unit": unit})
    return entries


class AntonPaarNHTIndentParser:
    """
    Parser for a single Anton Paar NHT TXT file (one indentation).
    Produces ParseResult matching characterization/nanoindentation/PMDCo simplified schema.

    The load-displacement table is read by MappingParser with a mapping
    profile (default: the built-in ``nanoindentation/anton_paar_nht_en``),
    which also describes its columns.  This class adds the header block and
    the results.

    Supply specimen_iri as an override to Transformer.run(); the parent
    experiment is linked as a DSMS linked k-item, not as a schema field.
    test_name defaults to "Indent #NNN" and can also be overridden.

    Parameters
    ----------
    profile:
        Built-in profile name, path to a YAML profile, or a profile dict
        (see docs/4_mapping-profiles.md).
    """

    def __init__(self, profile: Union[str, Path, dict] = DEFAULT_PROFILE) -> None:
        self.table_parser = MappingParser(profile)

    def parse(self, path: Path) -> ParseResult:
        path = Path(path)
        _session, result = parse_individual_file(path)

        simplified: dict = {
            "test_name":    f"Indent #{result.index:03d}",
            "indent_index": result.index,
            "format":       "Anton Paar NHT TXT",
        }
        if result.timestamp:
            simplified["test_date"] = result.timestamp.isoformat()
        if result.x_pos is not None:
            simplified["x_position"] = result.x_pos
        if result.y_pos is not None:
            simplified["y_position"] = result.y_pos
        if result.warnings:
            simplified["analysis_warnings"] = "\n".join(result.warnings)
        entries = _result_entries(result)
        if entries:
            simplified["results"] = entries

        # The table and its column descriptions come from the mapping profile.
        # characterization/nanoindentation/PMDCo writes the descriptions from
        # simplified["columns"] in its own transform.
        table = self.table_parser.parse(path)
        if table.simplified_json.get("columns"):
            simplified["columns"] = table.simplified_json["columns"]

        return ParseResult(
            simplified_json=simplified,
            timeseries=table.timeseries,
            column_iris=table.column_iris,
            column_units=table.column_units,
        )
