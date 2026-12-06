"""
Tests for MappingParser and the built-in mapping profiles.

Fixtures in tests/data are synthetic files that reproduce the layout of each
source format (header block, separator, decimal mark, units row, encoding).
"""
import json
import warnings
from pathlib import Path

import pandas as pd
import pytest
import rdflib

from semantic_transformers import MappingParser, Transformer, list_profiles

DATA = Path(__file__).parent / "data"
QK = "http://qudt.org/vocab/quantitykind/"
UNIT = "http://qudt.org/vocab/unit/"


def _cols(result) -> dict:
    return {c["name"]: c for c in result.simplified_json["columns"]}


# ---------------------------------------------------------------------------
# Built-in profiles
# ---------------------------------------------------------------------------

def test_builtin_profiles_listed():
    assert {
        "tensile_test/zwick_testxpert3_de",
        "tensile_test/zwick_legacy_de",
        "tensile_test/zwick_en_semicolon",
        "nanoindentation/anton_paar_nht_en",
    } <= set(list_profiles())


# Every built-in profile with its synthetic example file in tests/data/.
BUILTIN_EXAMPLES = [
    # profile,                          example file,                     rows, columns
    ("tensile_test/zwick_testxpert3_de", "example_tensile_test.TXT", 82, 6),
    ("tensile_test/zwick_legacy_de", "example_zwick_legacy_de.txt", 10, 8),
    ("tensile_test/zwick_en_semicolon", "example_zwick_en_semicolon.txt", 10, 5),
    ("nanoindentation/anton_paar_nht_en", "example_anton_paar_nht_en.txt", 8, 5),
]


def test_every_builtin_profile_has_an_example():
    assert {e[0] for e in BUILTIN_EXAMPLES} == set(list_profiles())


@pytest.mark.parametrize("profile,file,n_rows,n_cols", BUILTIN_EXAMPLES)
def test_profile_parses_its_format_without_warnings(profile, file, n_rows, n_cols):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = MappingParser.from_profile(profile).parse(DATA / file)
    df = result.timeseries
    assert df.shape == (n_rows, n_cols)
    assert all(pd.api.types.is_numeric_dtype(t) for t in df.dtypes)
    assert len(result.simplified_json["columns"]) == n_cols
    assert result.simplified_json["source_file"] == file
    assert result.simplified_json["dataset_name"] == Path(file).stem


def test_2026_profile_annotations():
    result = MappingParser.from_profile("tensile_test/zwick_testxpert3_de").parse(
        DATA / "example_tensile_test.TXT"
    )
    cols = _cols(result)
    assert cols["Standardkraft"] == {
        "name": "Standardkraft",
        "quantity_kind": QK + "Force",
        "unit_iri": UNIT + "N",
    }
    assert cols["Standardweg"]["property_iri"] == "https://w3id.org/pmd/tto/TTO_0000005"
    assert cols["Dehnung"]["unit_iri"] == UNIT + "PERCENT"
    assert result.simplified_json["format"] == "ZwickRoell testXpert III TXT (de)"
    # column_iris prefers the class, falls back to the quantity kind
    assert result.column_iris["Standardweg"] == "https://w3id.org/pmd/tto/TTO_0000005"
    assert result.column_iris["Standardkraft"] == QK + "Force"


def test_2022_profile_reads_comma_decimals_and_kilonewton():
    result = MappingParser.from_profile("tensile_test/zwick_legacy_de").parse(
        DATA / "example_zwick_legacy_de.txt"
    )
    assert result.timeseries["Kraft [kN]"].iloc[1] == pytest.approx(0.6)
    assert _cols(result)["Kraft [kN]"]["unit_iri"] == UNIT + "KiloN"


# ---------------------------------------------------------------------------
# Behaviour
# ---------------------------------------------------------------------------

def _profile(tmp_path, columns: dict, **file_cfg) -> dict:
    return {
        "name": "test",
        "file": {"separator": "\t", "header": {"skip_rows": 20}, "units_row": True, **file_cfg},
        "columns": columns,
    }


def test_unit_mismatch_with_units_row_warns(tmp_path):
    parser = MappingParser(_profile(tmp_path, {"Standardkraft": {"unit": "kN"}}))
    with pytest.warns(UserWarning, match="differs from the file's units row"):
        parser.parse(DATA / "example_tensile_test.TXT")


def test_unit_from_file(tmp_path):
    parser = MappingParser(_profile(tmp_path, {"Dehnung": {"unit_from_file": True}}))
    result = parser.parse(DATA / "example_tensile_test.TXT")
    assert _cols(result)["Dehnung"]["unit_iri"] == UNIT + "PERCENT"


def test_missing_column_warns_or_raises(tmp_path):
    cfg = _profile(tmp_path, {"Not there": {"unit": "N"}})
    with pytest.warns(UserWarning, match="not in file"):
        MappingParser(cfg).parse(DATA / "example_tensile_test.TXT")
    cfg["options"] = {"strict": True}
    with pytest.raises(ValueError, match="not in file"):
        MappingParser(cfg).parse(DATA / "example_tensile_test.TXT")


def test_unannotated_columns_stay_in_dataframe(tmp_path):
    result = MappingParser(_profile(tmp_path, {"Standardkraft": {"unit": "N"}})).parse(
        DATA / "example_tensile_test.TXT"
    )
    assert result.timeseries.shape[1] == 6
    assert [c["name"] for c in result.simplified_json["columns"]] == ["Standardkraft"]


def test_unresolvable_unit_fails_at_load(tmp_path):
    with pytest.raises(ValueError, match="cannot resolve unit"):
        MappingParser(_profile(tmp_path, {"X": {"unit": "N/mm²"}}))


def test_local_name_renaming_disambiguates(tmp_path):
    cfg = _profile(tmp_path, {
        "Standardweg":          {"quantity_kind": "Displacement", "unit": "mm"},
        "Traversenweg absolut": {"quantity_kind": "Displacement", "unit": "mm"},
        "Standardkraft":        {"quantity_kind": "Force", "unit": "N"},
    })
    cfg["options"] = {"column_names": "local_name"}
    result = MappingParser(cfg).parse(DATA / "example_tensile_test.TXT")
    names = set(_cols(result))
    assert names == {"Force", "Displacement_Standardweg", "Displacement_Traversenweg absolut"}
    assert names <= set(result.timeseries.columns)
    assert result.column_units["Force"] == UNIT + "N"


def test_from_manifest_config_accepts_legacy_mapping(tmp_path):
    """Pipeline manifest configs (JSON key/iri/unit_iri lists) keep working."""
    mapping = tmp_path / "zwick.json"
    mapping.write_text(json.dumps([
        {"key": "Standardkraft", "iri": "https://qudt.org/vocab/quantitykind/Force",
         "unit_iri": "http://qudt.org/vocab/unit/N"},
        {"key": "Standardweg", "iri": "https://w3id.org/pmd/tto/TTO_0000005",
         "unit_iri": "http://qudt.org/vocab/unit/MilliM"},
    ]))
    parser = MappingParser.from_manifest_config({
        "sep": "\t", "decimal": ".", "encoding": "utf-8",
        "metadata_rows": 20, "has_units_row": True, "column_mapping": str(mapping),
    })
    cols = _cols(parser.parse(DATA / "example_tensile_test.TXT"))
    # legacy behaviour: columns renamed to IRI local names
    assert cols["Force"]["quantity_kind"] == QK + "Force"          # https → http, moved
    assert "property_iri" not in cols["Force"]
    assert cols["TTO_0000005"]["property_iri"] == "https://w3id.org/pmd/tto/TTO_0000005"


# ---------------------------------------------------------------------------
# Transformer integration (inline schema, no semantic-schemas checkout needed)
# ---------------------------------------------------------------------------

_TRANSFORM = """{
  "id": "ds-1", "type": "Dataset", "label": dataset_name,
  "timeseries_column": [$map(columns, function($c) {
    {"id": "ds-1-" & $replace($c.name, " ", "_"), "type": "Column", "col_name": $c.name}
  })]
}"""

_CONTEXT = """\
'@context':
  '@base': 'https://example.org/'
  id: '@id'
  type: '@type'
  Dataset: 'http://www.w3.org/ns/dcat#Dataset'
  Column: 'http://www.w3.org/ns/csvw#Column'
  label: 'http://www.w3.org/2000/01/rdf-schema#label'
  timeseries_column: {'@id': 'http://www.w3.org/ns/csvw#column', '@type': '@id'}
  col_name: 'http://www.w3.org/ns/csvw#name'
"""


@pytest.mark.parametrize("profile,file,n_rows,n_cols", BUILTIN_EXAMPLES)
def test_transformer_run_on_every_example(tmp_path, profile, file, n_rows, n_cols):
    """Each example file goes through Transformer.run(); every column is described once.

    The transform writes csvw:Column nodes (like dataset/timeseries/CSVW), so
    the Transformer adds none of its own (see "Who writes the column
    descriptions" in docs/2_adding-a-parser.md).  The full chain with the real
    schema and its SHACL shapes is tested in semantic-schemas
    (tests/test_transformer_shacl.py).
    """
    (tmp_path / "t.jsonata").write_text(_TRANSFORM)
    (tmp_path / "s.yaml").write_text(_CONTEXT)
    t = Transformer(
        MappingParser.from_profile(profile),
        jsonata=tmp_path / "t.jsonata",
        oold_schema=tmp_path / "s.yaml",
    )
    result = t.run(DATA / file)
    g = result.flat_graph
    csvw = rdflib.Namespace("http://www.w3.org/ns/csvw#")
    assert not set(g.subjects(rdflib.RDF.type, csvw.Table))     # no Transformer table
    assert len(set(g.subjects(rdflib.RDF.type, csvw.Column))) == n_cols
    assert result.dataframe.shape == (n_rows, n_cols)
