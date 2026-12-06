"""
Unit tests for the Transformer class.

Uses a minimal inline schema (transform + context written to a tmp directory)
and a hand-rolled mock parser so these tests have no dependency on
semantic-schemas or any real instrument file.
"""
import json
from pathlib import Path

import pandas as pd
import pytest
import rdflib

from semantic_transformers import Transformer, TransformResult, ParseResult


# ---------------------------------------------------------------------------
# Minimal schema fixtures
# ---------------------------------------------------------------------------

# A JSONata transform that maps two simplified fields to an OO-LD document.
_TRANSFORM = """{
    "id": "test-run-1",
    "type": "TestProcess",
    "label": test_name,
    "temperature": temperature
}"""

# A minimal OO-LD context that makes the document above parseable as JSON-LD.
_CONTEXT_YAML = """\
'@context':
  '@base': 'https://example.org/'
  id: '@id'
  type: '@type'
  TestProcess: 'https://example.org/vocab/TestProcess'
  label: 'http://www.w3.org/2000/01/rdf-schema#label'
  temperature: 'https://example.org/vocab/temperature'
"""


@pytest.fixture()
def schema_dir(tmp_path):
    """Write minimal transform and context files and return the schema root."""
    simplified = tmp_path / "simplified"
    simplified.mkdir()
    (simplified / "transform.jsonata").write_text(_TRANSFORM, encoding="utf-8")

    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "schema.oold.yaml").write_text(_CONTEXT_YAML, encoding="utf-8")

    return tmp_path


@pytest.fixture()
def mock_extraction():
    """A hand-rolled ParseResult with known values."""
    return ParseResult(
        simplified_json={"test_name": "mock-run", "temperature": 23.0},
        timeseries=pd.DataFrame({"force": [0.0, 100.0, 200.0], "extension": [0.0, 1.0, 2.0]}),
        column_iris={"force": "https://example.org/vocab/Force"},
        column_units={"force": "http://qudt.org/vocab/unit/N"},
    )


class MockParser:
    def __init__(self, result: ParseResult):
        self._result = result

    def parse(self, path: Path) -> ParseResult:
        return self._result


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_transformer_returns_transform_result(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    assert isinstance(result, TransformResult)


def test_transformer_oold_doc_contains_transform_output(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    assert result.oold_doc["label"] == "mock-run"
    assert result.oold_doc["temperature"] == 23.0


def test_transformer_override_wins_over_parser(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv", test_name="overridden")

    assert result.oold_doc["label"] == "overridden"


def test_transformer_graph_is_non_empty(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    flat = rdflib.Graph()
    for s, p, o, _ in result.graph.quads():
        flat.add((s, p, o))

    assert len(flat) > 0


def test_transformer_graph_contains_expected_type(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    flat = rdflib.Graph()
    for s, p, o, _ in result.graph.quads():
        flat.add((s, p, o))

    VOCAB = rdflib.Namespace("https://example.org/vocab/")
    typed_subjects = list(flat.subjects(rdflib.RDF.type, VOCAB.TestProcess))
    assert len(typed_subjects) == 1


def test_transformer_dataframe_is_passed_through(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    assert result.dataframe is not None
    assert list(result.dataframe.columns) == ["force", "extension"]
    assert len(result.dataframe) == 3


def test_transformer_column_metadata_passed_through(schema_dir, mock_extraction):
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    assert result.column_iris == {"force": "https://example.org/vocab/Force"}
    assert result.column_units == {"force": "http://qudt.org/vocab/unit/N"}


def test_transformer_none_timeseries_is_allowed(schema_dir):
    no_ts = ParseResult(
        simplified_json={"test_name": "no-ts", "temperature": 20.0},
        timeseries=None,
    )
    transformer = Transformer(
        parser=MockParser(no_ts),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    result = transformer.run("ignored.csv")

    assert result.dataframe is None


# ---------------------------------------------------------------------------
# Who writes the column descriptions (see docs/2_adding-a-parser.md)
# ---------------------------------------------------------------------------

_CSVW = rdflib.Namespace("http://www.w3.org/ns/csvw#")

# A transform that writes its own column node, like dataset/timeseries/CSVW.
_TRANSFORM_WITH_COLUMNS = """{
    "id": "test-run-1",
    "type": "TestProcess",
    "label": test_name,
    "column": [{"id": "test-run-1-col-force", "type": "Column", "col_name": "force"}]
}"""

_CONTEXT_WITH_COLUMNS_YAML = _CONTEXT_YAML + """\
  Column: 'http://www.w3.org/ns/csvw#Column'
  column: {'@id': 'http://www.w3.org/ns/csvw#column', '@type': '@id'}
  col_name: 'http://www.w3.org/ns/csvw#name'
"""


def _n_columns(graph) -> int:
    return len(set(graph.subjects(rdflib.RDF.type, _CSVW.Column)))


def test_transformer_adds_columns_when_transform_writes_none(schema_dir, mock_extraction):
    """Characterization-style schema: the Transformer describes the columns."""
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=schema_dir / "simplified" / "transform.jsonata",
        oold_schema=schema_dir / "specs" / "schema.oold.yaml",
    )
    g = transformer.run("ignored.csv").graph
    assert _n_columns(g) == 1
    assert len(set(g.subjects(rdflib.RDF.type, _CSVW.Table))) == 1


def test_transformer_skips_columns_when_transform_wrote_them(tmp_path, mock_extraction, caplog):
    """CSVW-style schema: the transform describes the columns, the Transformer adds nothing."""
    (tmp_path / "t.jsonata").write_text(_TRANSFORM_WITH_COLUMNS, encoding="utf-8")
    (tmp_path / "s.yaml").write_text(_CONTEXT_WITH_COLUMNS_YAML, encoding="utf-8")
    transformer = Transformer(
        parser=MockParser(mock_extraction),
        jsonata=tmp_path / "t.jsonata",
        oold_schema=tmp_path / "s.yaml",
    )
    with caplog.at_level("INFO", logger="semantic_transformers.transformer"):
        g = transformer.run("ignored.csv").graph
    assert _n_columns(g) == 1                                        # only the transform's column
    assert not set(g.subjects(rdflib.RDF.type, _CSVW.Table))         # no Transformer table
    assert "already contains column descriptions" in caplog.text


# ---------------------------------------------------------------------------
# semantic_schema= resolution: generated JSON preferred, YAML fallback
# ---------------------------------------------------------------------------

def test_semantic_schema_url_prefers_generated_json(monkeypatch, mock_extraction):
    from semantic_transformers import transformer as tmod

    base = "https://raw.githubusercontent.com/org/repo/main/schemas/x/Y/specs/"
    files = {
        base + "transform.simplified.jsonata": _TRANSFORM,
        base + "schema.oold.generated.json": json.dumps(
            {"@context": {"@base": "https://generated.example.org/", "id": "@id",
                          "type": "@type", "TestProcess": "https://example.org/vocab/TestProcess"}}
        ),
        base + "schema.oold.yaml": _CONTEXT_YAML,
        base + "schema.simplified.json": "{}",
    }
    monkeypatch.setattr(tmod, "_read_text", lambda src: files[str(src)])

    t = Transformer(
        parser=MockParser(mock_extraction),
        semantic_schema="https://github.com/org/repo/tree/main/schemas/x/Y/",
    )
    assert t._base == "https://generated.example.org/"


def test_semantic_schema_url_falls_back_to_yaml_on_404(monkeypatch, mock_extraction):
    import urllib.error

    from semantic_transformers import transformer as tmod

    base = "https://raw.githubusercontent.com/org/repo/old-tag/schemas/x/Y/specs/"
    files = {
        base + "transform.simplified.jsonata": _TRANSFORM,
        base + "schema.oold.yaml": _CONTEXT_YAML,
        base + "schema.simplified.json": "{}",
    }

    def fake_read(src):
        if str(src) not in files:
            raise urllib.error.HTTPError(str(src), 404, "Not Found", None, None)
        return files[str(src)]

    monkeypatch.setattr(tmod, "_read_text", fake_read)

    t = Transformer(
        parser=MockParser(mock_extraction),
        semantic_schema="https://github.com/org/repo/tree/old-tag/schemas/x/Y/",
    )
    assert t._base == "https://example.org/"


def test_default_graph_on_old_and_new_rdflib():
    from semantic_transformers.transformer import _default_graph

    g = rdflib.Dataset()
    assert _default_graph(g) is g.default_graph

    class OldDataset:  # rdflib < 7.1: only default_context
        default_context = object()

    assert _default_graph(OldDataset()) is OldDataset.default_context
