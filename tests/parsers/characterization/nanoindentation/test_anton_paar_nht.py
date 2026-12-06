"""
Tests for the Anton Paar NHT individual-indent parser.

The fixture tests/data/example_anton_paar_nht_en.txt reproduces the structure
of an individual NHT export (header block, results, "Measured values" table)
with made-up values.  The table is read with the built-in mapping profile
nanoindentation/anton_paar_nht_en; tests/test_mapping_parser.py checks the
profile on its own.

These tests use an inline schema, so no semantic-schemas checkout is needed.
The full chain with the real characterization/nanoindentation/PMDCo schema and its
SHACL shapes belongs in semantic-schemas, tests/test_transformer_shacl.py.
"""
import shutil
from pathlib import Path

import pytest
import rdflib

from semantic_transformers import Transformer
from semantic_transformers.parsers.characterization.nanoindentation.anton_paar_nht import (
    AntonPaarNHTIndentParser,
    parse_individual_file,
)

DATA = Path(__file__).resolve().parents[3] / "data"
FIXTURE = DATA / "example_anton_paar_nht_en.txt"
NANO = "https://w3id.org/emmo/domain/nanoindentation#EMMO_"
QK = "http://qudt.org/vocab/quantitykind/"
COLUMNS = ["Time", "Pd", "Fn", "FnRef", "SegmentID"]


@pytest.fixture(scope="module")
def parsed():
    return AntonPaarNHTIndentParser().parse(FIXTURE)


def test_parser_reads_header_results_and_table(parsed):
    assert list(parsed.timeseries.columns) == COLUMNS
    assert parsed.timeseries.shape == (8, 5)
    assert parsed.timeseries["Fn"].iloc[1] == 6.0          # comma decimal
    assert parsed.simplified_json["x_position"] == 0.0
    assert {r["name"] for r in parsed.simplified_json["results"]} >= {
        "Hardness HIT", "Maximum Force Fmax",
    }


def test_settings_from_header_block():
    session, result = parse_individual_file(FIXTURE)
    assert session.instrument_sn == "01-00000"
    assert session.control_mode == "Constant strain rate loading"
    assert session.max_depth == 2000.0
    assert session.acquisition_rate == 10.0
    assert session.date == "2026-02-26"
    assert session.indentations == [result]
    assert (result.x_pos, result.y_pos, result.z_pos) == (0.0, 0.0, 1.234)


def test_result_names_follow_iso_14577_and_units_come_from_file(tmp_path):
    f = tmp_path / "Indent #001.TXT"
    text = FIXTURE.read_text(encoding="utf-8").replace(
        "Fmax = 50,00 mN\n",
        "Fmax = 50,00 mN\nE* = 86,04 GPa\nEr = 80,00 GPa\n"
        "S = 0,123 mN/µm\nAp = 12,5 µm²\nhc = 1650 nm\n",
    )
    f.write_text(text, encoding="utf-8")
    results = {
        r["name"]: (r["value"], r["unit"])
        for r in AntonPaarNHTIndentParser().parse(f).simplified_json["results"]
    }
    assert results["Indentation Modulus EIT"] == (78.3, "GPa")
    assert results["Plane Strain Modulus E*"] == (86.04, "GPa")
    assert results["Reduced Modulus Er"] == (80.0, "GPa")
    assert results["Contact Stiffness S"] == (0.123, "mN/um")
    assert results["Projected Contact Area Ap"] == (12.5, "um2")
    assert results["Contact Depth hc"] == (1650.0, "nm")


def test_indent_index_from_file_name(tmp_path):
    f = tmp_path / "Indent #007.TXT"
    shutil.copy(FIXTURE, f)
    sj = AntonPaarNHTIndentParser().parse(f).simplified_json
    assert sj["indent_index"] == 7
    assert sj["test_name"] == "Indent #007"


def test_parser_emits_columns_in_csvw_column_model(parsed):
    """characterization/nanoindentation/PMDCo writes the columns from this list."""
    cols = {c["name"]: c for c in parsed.simplified_json["columns"]}
    assert list(cols) == COLUMNS
    assert cols["Fn"] == {
        "name": "Fn",
        "property_iri": NANO + "9a42c0cf-f0b5-52cd-b56d-5aa83d63688b",
        "quantity_kind": QK + "Force",
        "unit_iri": "http://qudt.org/vocab/unit/MilliN",
    }
    assert "property_iri" not in cols["FnRef"]          # no verified class
    assert "quantity_kind" not in cols["SegmentID"]
    assert parsed.column_units["Pd"] == "http://qudt.org/vocab/unit/MicroM"


def test_own_profile(tmp_path):
    """Another profile (path or dict) replaces the built-in one."""
    profile = {
        "file": {"separator": "\t", "decimal": ",", "header": {"marker": "Measured values"},
                 "units_row": True},
        "columns": {"Fn": {"quantity_kind": "Force", "unit": "mN"}},
    }
    result = AntonPaarNHTIndentParser(profile).parse(FIXTURE)
    assert [c["name"] for c in result.simplified_json["columns"]] == ["Fn"]
    assert result.simplified_json["indent_index"] == 1     # header still read


# Inline schema whose transform writes the column nodes itself, as
# characterization/nanoindentation/PMDCo does.  The Transformer detects them and adds
# no table or columns of its own (see "Who writes the column descriptions" in
# docs/2_adding-a-parser.md).
_TRANSFORM = """{
  "id": "indent-1", "type": ["Dataset", "Table"], "label": test_name,
  "timeseries_column": [$map(columns, function($c, $i) {
    {"id": "indent-1-col-" & $string($i), "type": ["Column"], "col_name": $c.name}
  })]
}"""
_SCHEMA = """\
'@context':
  '@base': 'https://example.org/'
  id: '@id'
  type: '@type'
  Dataset: 'http://www.w3.org/ns/dcat#Dataset'
  Table: 'http://www.w3.org/ns/csvw#Table'
  Column: 'http://www.w3.org/ns/csvw#Column'
  label: 'http://www.w3.org/2000/01/rdf-schema#label'
  timeseries_column: {'@id': 'http://www.w3.org/ns/csvw#column', '@type': '@id'}
  col_name: 'http://www.w3.org/ns/csvw#name'
"""


def test_transformer_describes_each_column_once(tmp_path):
    (tmp_path / "t.jsonata").write_text(_TRANSFORM)
    (tmp_path / "s.yaml").write_text(_SCHEMA)
    g = Transformer(
        AntonPaarNHTIndentParser(),
        jsonata=tmp_path / "t.jsonata",
        oold_schema=tmp_path / "s.yaml",
    ).run(FIXTURE).flat_graph
    csvw = rdflib.Namespace("http://www.w3.org/ns/csvw#")
    assert len(set(g.subjects(rdflib.RDF.type, csvw.Table))) == 1     # the transform's table only
    assert len(set(g.subjects(rdflib.RDF.type, csvw.Column))) == 5
