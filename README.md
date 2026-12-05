# semantic-transformers

A library and a curated collection of parsers that bridge raw instrument output
files and the [semantic-schemas](../semantic-schemas/) knowledge graph pipeline.

## What this repository contains

```text
semantic-transformers/
  src/semantic_transformers/   Python library (Transformer, MappingParser, QuickMapper, …)
    profiles/                  Mapping profiles (table layout + column descriptions), one YAML per source
      <use_case>/<source>.yaml
    parsers/                   Machine-specific file parsers
      <domain>/                Mirrors the semantic-schemas folder structure
        <specialisation>/
          <instrument>/        One folder per instrument model
            parser.py          Language-agnostic parsing logic
            README.md          Quick-start, schema compatibility, and known limitations
            CHANGELOG.md       Schema compatibility history
            <lang>/            Older parsers only (testXpert III): column_mapping.json per export language
  docs/                        Guides for users and contributors
```

## The two parts

### 1. The library (`src/semantic_transformers/`)

| Class | Role |
|---|---|
| `Parser` | Protocol to implement when adding support for a new instrument |
| `ParseResult` | What every parser returns: simplified JSON + DataFrame |
| `Transformer` | Runs parsing → JSONata transform → RDF graph |
| `TransformResult` | What `Transformer.run()` returns: RDF graph + DataFrame |
| `MappingParser` | Reads any delimited time-series file with a mapping profile; output feeds the `dataset/timeseries/CSVW` schema |
| `QuickMapper` | Turns any tabular file into RDF using a simple YAML mapping (no parser, no schema) |

### 2. The parsers (`src/semantic_transformers/parsers/`)

Each parser targets a specific instrument model. The folder path mirrors the
`schemas/` tree in `semantic-schemas`:

| Schema | Instrument | Import path |
|---|---|---|
| `characterization/tensile-test/TTO` | Zwick/Roell (testXpert III) | `semantic_transformers.parsers.characterization.tensile_test.testxpert_iii` |

### 3. The mapping profiles (`src/semantic_transformers/profiles/`)

Many time-series files (a tensile test curve, a sensor log, ...) are plain
tables with a few header lines on top. They differ only in layout: where the
column header is, the separator, the decimal mark, and the column names.
Instead of a Python parser per layout, one general parser (`MappingParser`)
reads them all, and a **mapping profile** describes each layout.

A profile is a short YAML file. It says:

- **how to read the file:** separator, decimal mark, encoding, where the
  column header is (a fixed number of rows, or the line after a marker text),
  and whether a units row follows;
- **what each column measures:** QUDT quantity kind, unit, and optionally an
  ontology class.

```yaml
name:        tensile_test/zwick_testxpert3_de
description: ZwickRoell testXpert III export (de), quoted header + units row
format:      ZwickRoell testXpert III TXT (de)
file:
  separator: "\t"
  decimal:   "."
  header:
    skip_rows: 20
  units_row: true
columns:
  Standardkraft:
    quantity_kind: Force
    unit: N
```

`MappingParser` writes this into the simplified input of the
[`dataset/timeseries/CSVW`](https://github.com/semantic-dataspace/semantic-schemas/tree/main/schemas/dataset/timeseries/CSVW)
schema, whose transform turns it into RDF. Every profile field, how to write
a profile, and rules for AI assistants are in
[Mapping profiles](docs/4_mapping-profiles.md); the
[time-series notebook](docs/5_timeseries-datasets.ipynb) walks from a file to
validated RDF.

**Built-in profiles** ship with the package, in
`profiles/<use_case>/<source>.yaml`. `<use_case>` groups profiles by kind of
measurement; `<source>` names the instrument and export layout (never a
person, partner or project). `list_profiles()` lists them:

| Profile | Source |
|---|---|
| `tensile_test/zwick_testxpert3_de` | ZwickRoell testXpert III export (de), 20 header rows + units row |
| `tensile_test/zwick_legacy_de` | ZwickRoell legacy export (de), header after `Kanalbelegung`, comma decimal |
| `tensile_test/zwick_en_semicolon` | ZwickRoell export (en), semicolon separated |
| `nanoindentation/anton_paar_nht_en` | Anton Paar NHT individual indent file (en); used by `AntonPaarNHTIndentParser` |

**Your own profile** can live anywhere: `MappingParser.from_profile("path/to/my_profile.yaml")`.
Add it to the built-in profiles (with a synthetic example file in
`tests/data/` and a test) when others are likely to have the same layout.

**Schema compatibility:** tested against `dataset/timeseries/CSVW` v0.2.0.

## Installation

### Using pip (recommended)

```bash
# Install the transformers library
pip install semantic-transformers

# Optional: install optional dependencies
pip install semantic-transformers[excel]  # for Excel file support
pip install semantic-transformers[dev]    # for development and testing
```

### Development installation

Both repositories are designed to be cloned as siblings under a shared folder:

```bash
mkdir semantic-dataspace && cd semantic-dataspace

git clone https://github.com/Semantic-Dataspace/semantic-schemas
git clone https://github.com/Semantic-Dataspace/semantic-transformers

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -e semantic-transformers/
pip install jupyterlab            # only needed for the interactive notebooks
```

## Two ways to use this library

### Option A: you have a supported instrument

Use a ready-made parser and the matching schema notebook. For a Zwick/Roell
tensile test:

```bash
jupyter lab semantic-schemas/schemas/characterization/tensile-test/TTO/docs/2_tensile_test_csv_workflow.ipynb
```

Edit **Step 0** (one line, point to your file) and run all cells. Done.

### Option B: you have a time-series file and want a dataset k-item

Use `MappingParser` with a built-in profile, or write a profile for your
source (a few lines of YAML, see [Mapping profiles](docs/4_mapping-profiles.md)):

```python
from semantic_transformers import MappingParser, Transformer

parser = MappingParser.from_profile("tensile_test/zwick_testxpert3_de")
result = Transformer(
    parser,
    semantic_schema="semantic-schemas/schemas/dataset/timeseries/CSVW/",
).run("my_test.TXT")
```

### Option C: you have a tabular file and only need quick RDF

Use `QuickMapper`. Provide a short YAML that names the columns and points each
one at an ontology class IRI:

```python
from semantic_transformers import QuickMapper

mapping = {
    "label": "my experiment",
    "columns": {
        "Force": {
            "iri":  "https://w3id.org/pmd/tto/StandardForce",
            "unit": "http://qudt.org/vocab/unit/N",
        },
        "Extension": {
            "iri": "https://w3id.org/pmd/tto/Extension",
        },
    },
}

result = QuickMapper(mapping).run("my_data.csv")
print(result.graph.serialize(format="turtle"))
print(result.dataframe.head())
```

Supported file formats: CSV, TSV, Excel (.xlsx), Parquet, JSON.
See the [QuickMapper notebook](docs/3_quickstart-mapping.ipynb) for a guided walkthrough.

## Contributing

To contribute or run tests locally, see [CONTRIBUTING.md](CONTRIBUTING.md) for setup
and development workflow instructions.

## Documentation

- [Getting started](docs/1_getting-started.md): convert your first instrument file
- [QuickMapper walkthrough](docs/3_quickstart-mapping.ipynb): turn any tabular file into RDF
- [Adding a parser](docs/2_adding-a-parser.md): support a new instrument or handle file variants
- [Mapping profiles](docs/4_mapping-profiles.md): describe a time-series file layout in YAML, no Python needed
- [Time-series datasets walkthrough](docs/5_timeseries-datasets.ipynb): file → profile → RDF → SHACL → SPARQL → DSMS
