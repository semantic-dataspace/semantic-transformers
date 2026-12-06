"""
MappingParser: read any delimited measurement file with a YAML mapping profile
and produce input for the ``dataset/timeseries/CSVW`` semantic schema.

One parser, many sources
------------------------
Time-series files differ between machines and export templates, but
the *structure* of the problem is always the same: find the column header,
read the numbers, say what each column measures.  ``MappingParser`` does the
reading; everything that differs between sources lives in a **mapping profile**
(a small YAML file).  Domain experts add a new source by writing a profile,
not Python.

A Python parser is needed when values from the header block must go into a
domain schema, or when a file cannot be described this way
(several tables in one file, two files that must be merged, binary formats).
Such a parser can still read its table with a profile (see
``AntonPaarNHTIndentParser``).

Profile format
--------------
Full reference (every field, defaults, how to write a profile, rules for AI
assistants): ``docs/4_mapping-profiles.md``.  In short:

.. code-block:: yaml

    name:        tensile_test/zwick_testxpert3_de
    description: ZwickRoell testXpert III export, German
    format:      ZwickRoell testXpert III TXT (de)   # → dataset "format" field

    file:
      separator: "\\t"
      decimal:   "."
      encoding:  auto             # auto (UTF-8, else Latin-1) or an explicit codec
      header:
        skip_rows: 20             # fixed layout: rows before the column header
        # marker: "Kanalbelegung" # or: header is the first non-empty line after
                                  #     the first line containing this text
      units_row: true             # a units row follows the header

    columns:                      # only listed columns are annotated
      Standardkraft:
        quantity_kind: Force      # QUDT quantity kind (short name or IRI)
        unit: N                   # unit alias, QUDT local name, or IRI
      Standardweg:
        class: https://w3id.org/pmd/tto/TTO_0000005   # ontology class (rdf:type)
        quantity_kind: Displacement
        unit: mm
      Dehnung:
        unit_from_file: true      # take the unit from the file's units row

    options:
      column_names: original      # or "local_name": rename columns to the local
                                  # name of their class / quantity kind
      strict: false               # true: error if a profile column is missing

Usage
-----
.. code-block:: python

    from semantic_transformers import MappingParser, Transformer

    parser = MappingParser.from_profile("tensile_test/zwick_testxpert3_de")
    result = parser.parse("my_tensile_test.TXT")      # ParseResult

    # or straight to RDF with the semantic schema:
    t = Transformer(parser, semantic_schema="../semantic-schemas/schemas/dataset/timeseries/CSVW/")
    graph = t.run("my_tensile_test.TXT").graph

Built-in profiles live in ``semantic_transformers/profiles/<use_case>/<source>.yaml``;
see :func:`list_profiles`.  A path to your own YAML file works the same way.
"""

from __future__ import annotations

import csv
import io
import re
import warnings
from pathlib import Path
from typing import Any, Union

import yaml

from .parser import ParseResult, SchemaAwareParser
from .quick_mapper import _resolve_unit

_PROFILES_DIR = Path(__file__).parent / "profiles"
_QUDT_UNIT = "http://qudt.org/vocab/unit/"
_QUDT_QK = "http://qudt.org/vocab/quantitykind/"
_QUDT_QK_RE = re.compile(r"^https?://qudt\.org/vocab/quantitykind/")
_QUDT_LOCAL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")

TARGET_SCHEMA = "dataset/timeseries/CSVW"


# ---------------------------------------------------------------------------
# Profile discovery
# ---------------------------------------------------------------------------

def list_profiles() -> list[str]:
    """Return the names of all built-in mapping profiles (e.g. ``tensile_test/zwick_testxpert3_de``)."""
    return sorted(
        str(p.relative_to(_PROFILES_DIR).with_suffix("")).replace("\\", "/")
        for p in _PROFILES_DIR.rglob("*.yaml")
    )


def _load_profile(profile: Union[str, Path, dict]) -> dict:
    if isinstance(profile, dict):
        return profile
    p = Path(profile)
    if not p.exists():
        p = _PROFILES_DIR / f"{profile}.yaml"
    if not p.exists():
        raise FileNotFoundError(
            f"Mapping profile {str(profile)!r} not found. "
            f"Pass a path to a YAML file or one of: {', '.join(list_profiles())}"
        )
    return yaml.safe_load(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# IRI helpers
# ---------------------------------------------------------------------------

def _qudt_canonical(iri: str) -> str:
    """QUDT IRIs are http://, not https:// ."""
    return re.sub(r"^https://qudt\.org/", "http://qudt.org/", iri)


def _quantity_kind_iri(value: str | None) -> str | None:
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return _qudt_canonical(value)
    return _QUDT_QK + value


def _unit_iri(value: str | None, *, column: str) -> str | None:
    """Resolve a unit given as IRI, instrument alias ("mm", "kN") or QUDT local name ("MilliM")."""
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return _qudt_canonical(value)
    resolved = _resolve_unit(value)
    if resolved:
        return resolved
    if _QUDT_LOCAL_RE.match(value):
        return _QUDT_UNIT + value
    raise ValueError(
        f"Column {column!r}: cannot resolve unit {value!r}. "
        "Use a full QUDT IRI or a QUDT unit local name such as 'MegaPA'."
    )


def _local_name(iri: str) -> str:
    for sep in ("#", "/"):
        if sep in iri:
            return iri.rsplit(sep, 1)[-1]
    return iri


# ---------------------------------------------------------------------------
# Column specs
# ---------------------------------------------------------------------------

def _normalise_columns(columns: Any) -> dict[str, dict]:
    """
    Accept the profile ``columns`` mapping, or the legacy list form used by
    existing data pipelines (``pipeline_manifest.json``): ``[{"key": ..., "iri": ..., "unit_iri": ...}]``.

    In the legacy form ``iri`` may be a QUDT quantity kind or an ontology class;
    quantity kinds are recognised and moved to ``quantity_kind``.
    """
    if isinstance(columns, dict):
        return {str(k).strip(): dict(v or {}) for k, v in columns.items()}
    out: dict[str, dict] = {}
    for entry in columns or []:
        spec: dict = {}
        iri = entry.get("iri")
        if iri and _QUDT_QK_RE.match(iri):
            spec["quantity_kind"] = iri
        elif iri:
            spec["class"] = iri
        if entry.get("unit_iri"):
            spec["unit"] = entry["unit_iri"]
        out[str(entry["key"]).strip()] = spec
    return out


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class MappingParser(SchemaAwareParser):
    """
    Profile-driven parser for delimited measurement files.

    Implements the :class:`~semantic_transformers.Parser` protocol and emits
    the simplified input of the ``dataset/timeseries/CSVW`` schema, so it
    plugs straight into :class:`~semantic_transformers.Transformer`.

    Parameters
    ----------
    profile:
        Built-in profile name (see :func:`list_profiles`), path to a YAML
        profile, or an already-loaded profile dict.
    """

    def __init__(self, profile: Union[str, Path, dict]) -> None:
        cfg = _load_profile(profile)
        self.profile: dict = cfg
        self.name: str = cfg.get("name", str(profile) if not isinstance(profile, dict) else "inline")

        f = cfg.get("file", {})
        header = f.get("header", {})
        self._sep: str = f.get("separator", "\t")
        self._decimal: str = f.get("decimal", ".")
        self._encoding: str = f.get("encoding", "auto")
        self._skip_rows: int | None = header.get("skip_rows")
        self._marker: str | None = header.get("marker")
        self._units_row: bool = bool(f.get("units_row", False))
        if self._skip_rows is None and self._marker is None:
            self._skip_rows = 0

        self._columns = _normalise_columns(cfg.get("columns", {}))
        opts = cfg.get("options", {})
        self._column_names: str = opts.get("column_names", "original")
        self._strict: bool = bool(opts.get("strict", False))
        self._format: str | None = cfg.get("format")

        # Resolve units and quantity kinds once, so profile errors surface at load time.
        for col, spec in self._columns.items():
            spec["_unit"] = _unit_iri(spec.get("unit"), column=col)
            spec["_qk"] = _quantity_kind_iri(spec.get("quantity_kind"))

    # ------------------------------------------------------------------
    @classmethod
    def from_profile(cls, profile: Union[str, Path, dict]) -> "MappingParser":
        """Same as the constructor; reads well at call sites."""
        return cls(profile)

    @classmethod
    def from_manifest_config(cls, cfg: dict) -> "MappingParser":
        """
        Build a parser from a ``pipeline_manifest.json``
        ``dataset_parser`` block (``sep``, ``decimal``, ``encoding``,
        ``metadata_rows`` or ``header_marker``, ``has_units_row``,
        ``column_mapping``), so existing pipelines can switch without
        rewriting their configuration.
        """
        import json

        header = (
            {"marker": cfg["header_marker"]}
            if cfg.get("header_marker")
            else {"skip_rows": cfg.get("metadata_rows", 0)}
        )
        mapping = json.loads(Path(cfg["column_mapping"]).read_text(encoding="utf-8"))
        return cls({
            "name": Path(cfg["column_mapping"]).stem,
            "file": {
                "separator": cfg.get("sep", "\t"),
                "decimal":   cfg.get("decimal", "."),
                "encoding":  cfg.get("encoding", "latin-1"),
                "header":    header,
                "units_row": cfg.get("has_units_row", False),
            },
            "columns": mapping,
            # Legacy pipelines store dataframes under IRI local names.
            "options": {"column_names": "local_name"},
        })

    # ------------------------------------------------------------------
    def configure(self, schema: dict) -> None:  # SchemaAwareParser hook
        """Accept the target input schema from Transformer (nothing to coerce)."""

    # ------------------------------------------------------------------
    def parse(self, path: Union[str, Path]) -> ParseResult:
        path = Path(path)
        df, file_units = self._read(path)

        missing = [c for c in self._columns if c not in df.columns]
        if missing:
            msg = f"{path.name}: profile {self.name!r} columns not in file: {missing}"
            if self._strict:
                raise ValueError(msg)
            warnings.warn(msg, stacklevel=2)

        present = [c for c in self._columns if c in df.columns]
        names = {c: c for c in present}
        if self._column_names == "local_name":
            names = _disambiguate({
                c: _local_name(self._columns[c].get("class") or self._columns[c]["_qk"] or c)
                for c in present
            })

        columns: list[dict] = []
        column_iris: dict[str, str | None] = {}
        column_units: dict[str, str] = {}

        for col in present:
            spec = self._columns[col]
            name = names[col]
            unit = spec["_unit"]
            file_unit_str = file_units.get(col, "")
            file_unit = _resolve_unit(file_unit_str) if file_unit_str else None
            if spec.get("unit_from_file"):
                unit = file_unit
                if file_unit_str and not file_unit:
                    warnings.warn(
                        f"{path.name}: column {col!r} unit {file_unit_str!r} from file "
                        "is not in the alias table; set 'unit' in the profile.",
                        stacklevel=2,
                    )
            elif unit and file_unit and unit != file_unit:
                warnings.warn(
                    f"{path.name}: column {col!r} profile unit {_local_name(unit)} differs "
                    f"from the file's units row ({file_unit_str!r} → {_local_name(file_unit)}). "
                    "Check the profile.",
                    stacklevel=2,
                )

            cls_iri = spec.get("class")
            qk = spec["_qk"]
            entry: dict = {"name": name}
            if cls_iri:
                entry["property_iri"] = cls_iri
            if qk:
                entry["quantity_kind"] = qk
            if unit:
                entry["unit_iri"] = unit
                column_units[name] = unit
            columns.append(entry)
            column_iris[name] = cls_iri or qk

        df = df.rename(columns=names)

        simplified: dict = {"dataset_name": path.stem, "source_file": path.name}
        if self._format:
            simplified["format"] = self._format
        if columns:
            simplified["columns"] = columns

        return ParseResult(
            simplified_json=simplified,
            timeseries=df,
            column_iris=column_iris,
            column_units=column_units,
        )

    # ------------------------------------------------------------------
    def _read(self, path: Path):
        import pandas as pd

        lines = self._read_text(path).splitlines()
        header_idx = self._header_index(lines, path)

        def split(line: str) -> list[str]:
            return [c.strip() for c in next(csv.reader([line], delimiter=self._sep))]

        header = split(lines[header_idx])
        while header and not header[-1]:
            header.pop()

        data_start = header_idx + 1
        file_units: dict[str, str] = {}
        if self._units_row and data_start < len(lines):
            units = split(lines[data_start])
            file_units = {h: u for h, u in zip(header, units) if u}
            data_start += 1

        body = "\n".join(l for l in lines[data_start:] if l.strip())
        df = pd.read_csv(
            io.StringIO(body),
            sep=self._sep,
            decimal=self._decimal,
            header=None,
            skipinitialspace=True,
        )
        # Trailing separators produce empty extra columns: drop them.
        df = df.iloc[:, : len(header)]
        df.columns = header[: df.shape[1]]
        return df, file_units

    def _read_text(self, path: Path) -> str:
        """Decode with the profile encoding; ``auto`` tries UTF-8, then Latin-1."""
        if self._encoding != "auto":
            return path.read_text(encoding=self._encoding)
        raw = path.read_bytes()
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("latin-1")

    def _header_index(self, lines: list[str], path: Path) -> int:
        if self._marker is None:
            if self._skip_rows >= len(lines):
                raise ValueError(f"{path.name}: file has only {len(lines)} lines, skip_rows={self._skip_rows}")
            return int(self._skip_rows)
        marker_idx = next((i for i, l in enumerate(lines) if self._marker in l), None)
        if marker_idx is None:
            raise ValueError(
                f"{path.name}: header marker {self._marker!r} not found. "
                f"First lines:\n" + "\n".join(lines[:5])
            )
        idx = next((i for i in range(marker_idx + 1, len(lines)) if lines[i].strip()), None)
        if idx is None:
            raise ValueError(f"{path.name}: no header line after marker {self._marker!r}")
        return idx


def _disambiguate(rename: dict[str, str]) -> dict[str, str]:
    """When two columns map to the same local name, suffix with the original header."""
    counts: dict[str, int] = {}
    for new in rename.values():
        counts[new] = counts.get(new, 0) + 1
    return {
        old: (f"{new}_{old}" if counts[new] > 1 else new)
        for old, new in rename.items()
    }
