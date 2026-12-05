# Adding a parser

This guide covers two scenarios:

- **Your instrument file is similar to an existing parser**: adjust it with a
  config file or constructor arguments (no Python needed)
- **Your instrument has a completely different file format**: write a new
  parser from scratch

If your file is a single table under a header block and you only need its
columns described (a time-series dataset), you may not need a parser at all:
see [Mapping profiles](4_mapping-profiles.md).

---

## Scenario A: adapting an existing parser

If your machine exports a file that is *structurally similar* to one the
repository already handles (same section layout, just different label names,
a different metadata row count, or different column names), you can configure
the existing parser without touching Python.

### Using a config YAML (recommended)

Create a YAML file next to your data file and pass it to `from_config()`:

```yaml
# parser_config.yaml
metadata_rows: 15           # rows before the column-header row (default: 20)
strain_rate_label: null     # null = skip; use a label string to enable
meta_field_map:
  Temperature: temperature
  Standard:    test_standard
  Speed:       strain_rate
```

```python
from semantic_transformers.parsers.characterization.tensile_test.testxpert_iii import TestXpertIIIParser
from semantic_transformers import Transformer

transformer = Transformer(
    parser          = TestXpertIIIParser.from_config("parser_config.yaml"),
    semantic_schema = "/path/to/semantic-schemas/schemas/characterization/tensile-test/TTO/",
)
result = transformer.run("my_file.txt")
```

### Using keyword arguments

Pass the same settings directly as keyword arguments when constructing the parser:

```python
TestXpertIIIParser(
    metadata_rows     = 15,
    strain_rate_label = None,
    meta_field_map    = {
        "Temperature": "temperature",
        "Standard":    "test_standard",
    },
)
```

If you also need to use a custom `column_mapping.json` (to remap or rename
measurement columns), pass it as the first argument:

```python
TestXpertIIIParser(
    "/path/to/my_column_mapping.json",
    metadata_rows = 15,
)
```

---

## Scenario B: writing a new parser

Use this path when the file format is fundamentally different: different
section structure, binary format, or a machine family not yet in the
repository.

### Folder structure

```text
src/semantic_transformers/parsers/<domain>/<specialisation>/<instrument>/
  __init__.py    Re-exports the parser class
  parser.py      Parsing logic (header block, results, ...) → ParseResult
  README.md      Format specification, quick start, schema compatibility
  CHANGELOG.md   Schema compatibility history
src/semantic_transformers/profiles/<use_case>/<source>.yaml
                 Mapping profile for the file's table: layout and what each column measures
```

`parser.py` reads what only Python can read: the header block, a results
block, several tables, binary data. The **table** and the **description of
its columns** live in a [mapping profile](4_mapping-profiles.md); the parser
reads the table with `MappingParser` and that profile (Step 3). Each export
language or layout gets its own profile (e.g.
`nanoindentation/anton_paar_nht_en`), so a new language needs a new profile,
not new Python, as long as the header labels stay the same. Example: the
Anton Paar NHT parser (`parsers/characterization/nanoindentation/anton_paar_nht/`).

**Older parsers** (testXpert III) keep their column descriptions in a
`<lang>/column_mapping.json` per export language, with a `<lang>/__init__.py`
that pre-configures the parser. This still works, but new parsers use a
profile.

The folder path mirrors the `schemas/` tree in `semantic-schemas`, but
without the ontology subfolder. Directory names must use underscores (not
hyphens) to be valid Python identifiers. For example:

```text
schemas/characterization/tensile-test/TTO/                                     ← schema
src/semantic_transformers/parsers/characterization/tensile_test/testxpert_iii/ ← parser
```

### Step 1: choose the target schema

Decide which schema in `semantic-schemas` this parser feeds into. The
simplified JSON your parser produces must match the fields in that schema's
`specs/schema.simplified.json`.

### Step 2: create the folder

```bash
mkdir -p src/semantic_transformers/parsers/<domain>/<specialisation>/<instrument>/
```

### Step 3: write the parser

Start from the Anton Paar NHT parser
(`parsers/characterization/nanoindentation/anton_paar_nht/parser.py`): it
reads the header block and the results itself and hands the table to
`MappingParser`. The testXpert III parser shows the older pattern with
`column_mapping.json` and config-file options (Scenario A).

Your parser must implement one method:

```python
from semantic_transformers import ParseResult

class MyParser:
    def parse(self, path: Path) -> ParseResult:
        ...
        return ParseResult(
            simplified_json = { ... },  # fields matching the schema's simplified input
            timeseries      = df,        # pandas DataFrame or None
            column_iris     = { ... },  # column name → ontology class IRI
            column_units    = { ... },  # column name → QUDT unit IRI
        )
```

Rules:

- `simplified_json` must use field names from the target schema's
  `specs/schema.simplified.json`. Unknown keys are ignored by the
  JSONata transform.
- `timeseries` is optional. Pass `None` if the file has no tabular data.
- `column_iris` and `column_units` are optional.

#### Reading the table with a mapping profile

If the file contains one table under a header block, let `MappingParser`
read it with your profile (Step 4) and add what you read from the header:

```python
from semantic_transformers import MappingParser, ParseResult

class MyParser:
    def __init__(self, profile="<use_case>/<source>"):
        self.table_parser = MappingParser(profile)   # name, YAML path or dict

    def parse(self, path: Path) -> ParseResult:
        simplified = {...}                      # fields you read from the header block
        table = self.table_parser.parse(path)   # numbers + column descriptions
        simplified["columns"] = table.simplified_json.get("columns", [])
        return ParseResult(
            simplified_json = simplified,
            timeseries      = table.timeseries,
            column_iris     = table.column_iris,
            column_units    = table.column_units,
        )
```

`MappingParser` handles the separator, decimal mark, encoding, the header
marker and the units row, and warns when a profile unit disagrees with the
file. Users can pass their own profile to your parser for a file with a
different table layout. Set `simplified["columns"]` only for a CSVW dataset
schema (see the next section).

#### Optional: schema-driven type coercion

If your parser needs to cast raw string values to the types declared in the
schema (e.g. `"22.0"` → `float` for a `"number"` field), inherit from
`SchemaAwareParser` and implement `configure()`:

```python
from semantic_transformers import ParseResult
from semantic_transformers.parser import SchemaAwareParser

class MyParser(SchemaAwareParser):
    def configure(self, schema: dict) -> None:
        # Called automatically by Transformer with the loaded input schema.
        self._field_types = {
            name: prop.get("type", "string")
            for name, prop in schema.get("properties", {}).items()
        }

    def parse(self, path: Path) -> ParseResult:
        ...
```

`Transformer` detects `SchemaAwareParser` via `isinstance` and calls
`configure(schema)` at construction time, before the first `run()` call.
The user sees none of this; they just write
`Transformer(parser=MyParser(), semantic_schema=...)` as normal.

#### Who writes the column descriptions

For tabular data, only the column descriptions go into the knowledge graph
(column name, unit, what the column measures). The numbers stay in the
DataFrame. Exactly one of two places writes these descriptions, and the
`Transformer` decides on every run which one:

| The schema's transform... | Written by | Pattern | Example schemas |
|---|---|---|---|
| writes column nodes itself | the transform | defined by the schema; for new schemas the CSVW table schema (`csvw:tableSchema` → `csvw:Schema` → `csvw:column` → `csvw:Column`, with `qudt:hasUnit` and `obo:IAO_0000136` is about) | `dataset/timeseries/CSVW` and every schema extending it (e.g. `dataset/nanoindentation/PMDCo`), `dataset/dsc/*` |
| writes no column nodes | the `Transformer`, after the transform, from `column_iris` and `column_units` | the schema's `timeseries_pattern` block, or the default (`csvw:Table` + `csvw:Column`, unit via `obo:IAO_0000039`) | `characterization/tensile-test/*`, `characterization/nanoindentation/*` |

The rule: if the transform output already contains a node typed with the
pattern's `column_type` (default `csvw:Column`), the `Transformer` adds
nothing and logs an INFO message. Columns are therefore never described
twice, and a schema author does not need to set anything.

What this means for your parser:

- **Target schema is a CSVW dataset schema** (`dataset/timeseries/CSVW` or a
  schema extending it): put the column descriptions into
  `simplified_json["columns"]` with the fields of that schema's
  `schema.simplified.json` (`name`, `property_iri`, `quantity_kind`,
  `unit_iri`). The transform writes them.
- **Any other schema**: fill `column_iris` and `column_units`. The
  `Transformer` writes them.
- Filling both is fine, for example when a parser serves both kinds of
  schema. `column_iris` and `column_units` are always returned in the
  `TransformResult`, whether or not they were written to the graph.

New schemas should use the CSVW column model (see the
[semantic-schemas time-series dataset](https://github.com/semantic-dataspace/semantic-schemas/tree/main/schemas/dataset/timeseries/CSVW)).
The `Transformer` step is kept for the existing characterization schemas.

### Step 4: describe the columns with a mapping profile

Write `src/semantic_transformers/profiles/<use_case>/<source>.yaml` as
described in [Mapping profiles](4_mapping-profiles.md): the table layout
(separator, decimal mark, header marker or row, units row) and, for each
column, its QUDT quantity kind, unit and, where verified, ontology class.
Add it as a built-in profile with a synthetic example file in `tests/data/`
and an entry in `BUILTIN_EXAMPLES` (see
[Adding a built-in profile](4_mapping-profiles.md#built-in-profiles)).

Columns the profile does not list stay in the DataFrame but are not
described.

If a profile cannot read your table (several tables in one file, binary
data), read it in Python and fill `column_iris` and `column_units` (or
`simplified_json["columns"]`) yourself.

### Step 5: write README.md and CHANGELOG.md

Place both files in the instrument folder (e.g. `testxpert_iii/`), not inside
a locale subfolder.

**README.md** — use the testXpert III README as a template. Include:

- **Schema compatibility**: the `semantic-schemas` path and the current tested version.
  Update this table whenever you re-test against a newer schema release.
  Link to `CHANGELOG.md` for the full history.
- **Supported instruments**: brand, models, software version, export format.
- **File format**: the format spec (section layout, row structure).
- **Locale variants**: one row per export language, with its mapping profile
  (older parsers: its `<lang>/` subfolder) and the labels it uses.
- **Quick start**: a minimal code snippet.
- **Known limitations**.

**CHANGELOG.md** — a compact compatibility table mapping parser versions to schema
versions (use the testXpert III CHANGELOG as a template). This is the authoritative
record of which parser release was tested against which schema release. It is not
shipped in the PyPI wheel; it is for contributors and schema maintainers.

### Step 6: test end-to-end

```python
from semantic_transformers.parsers.<domain>.<specialisation>.<instrument> import MyParser
from semantic_transformers import Transformer

transformer = Transformer(
    parser          = MyParser(),
    semantic_schema = '/path/to/semantic-schemas/schemas/.../',
)

result = transformer.run('my_test_file.csv')
print(json.dumps(result.oold_doc, indent=2))
print(result.graph.serialize(format='turtle'))
print(result.dataframe.head())
```

Validate against SHACL shapes to catch structural errors early:

```python
import pyshacl, rdflib

flat   = result.flat_graph   # rdflib.Graph with correct namespace bindings
shapes = rdflib.Graph().parse('/path/to/.../specs/shape.ttl')
conforms, _, report = pyshacl.validate(flat, shacl_graph=shapes, inference='rdfs')
print('Conforms:', conforms)
if not conforms:
    print(report)
```

### Submitting your parser

Open a pull request with:

- `parser.py`, `__init__.py`, `README.md` and `CHANGELOG.md` in the instrument folder
- The mapping profile in `profiles/<use_case>/`, with its entry in `BUILTIN_EXAMPLES`
- A synthetic sample file in `tests/data/` (real layout, invented values; never real data)
- A test module that runs `transformer.run()` on the sample file

The CI pipeline runs `nbmake` on the relevant schema notebook to confirm
end-to-end compatibility.
