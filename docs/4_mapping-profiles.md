# Mapping profiles

A **mapping profile** is a short YAML file that tells `MappingParser` how to
read one kind of measurement file and what each column measures. With a
profile, a new export format needs no Python code.

This page is the reference for profiles: what they are, every field, how to
write one, and rules for AI assistants that write profiles. For a worked
example from file to validated RDF, see the
[time-series datasets notebook](5_timeseries-datasets.ipynb).

---

## The idea in one picture

```text
measurement file ──► MappingParser + profile ──► simplified JSON ──► Transformer ──► RDF
   (any layout)        (the profile describes      (column names,      (schema          (dataset with
                        this layout)                units, ...)         dataset/          described
                                                                        timeseries/CSVW)  columns)
                                     └──► DataFrame (all numbers, unchanged)
```

Most time-series files (a tensile test curve, a sensor log, a DSC run) are a
table with a few header lines on top. Files from different machines or
export templates differ only in:

- where the column header starts,
- the separator and the decimal mark,
- the text encoding,
- whether a units row follows the header,
- the column names.

The profile records exactly these differences. `MappingParser` does the
reading. Only the **column descriptions** (name, unit, what the column
measures) go into the knowledge graph; the numbers stay in the DataFrame.

---

## When to use a profile, a parser, or QuickMapper

All three read tables. Pick by what you need:

| You need | Use | Output |
|---|---|---|
| A dataset with described columns that validates against a schema (`dataset/timeseries/CSVW`), for a file that is one table under a header block | **`MappingParser` + profile** | DataFrame + simplified JSON for `dataset/timeseries/CSVW` |
| Values from the header block in a domain schema (specimen, test conditions, results), several tables in one file, binary files, or files that must be combined | **A Python parser** (see [Adding a parser](2_adding-a-parser.md)), which can read its table with a profile | Simplified JSON for a domain schema, e.g. `characterization/tensile-test/TTO` |
| A quick look at a table as RDF, without a schema | **`QuickMapper`** (see [the quickstart notebook](3_quickstart-mapping.ipynb)) | RDF graph, not validated against a schema |

A profile does **not** read values from the header block (specimen name,
test speed, ...). If you need those in the knowledge graph, you need a
parser. The parser can still use a profile for the table: it reads the
header block itself and passes the file to `MappingParser`. Example:
`AntonPaarNHTIndentParser` reads the header and results of a nanoindentation
file and uses the profile `nanoindentation/anton_paar_nht_en` for the
load-displacement table.

---

## Using a profile

```python
from semantic_transformers import MappingParser, Transformer, list_profiles

list_profiles()                      # names of the built-in profiles

parser = MappingParser.from_profile("tensile_test/zwick_testxpert3_de")  # built-in, by name
parser = MappingParser.from_profile("path/to/my_profile.yaml")          # your own file
parser = MappingParser({"file": {...}, "columns": {...}})                # a dict

result = parser.parse("my_file.TXT")
result.timeseries          # pandas DataFrame with every column of the file
result.simplified_json     # input for the dataset/timeseries/CSVW schema

graph = Transformer(
    parser,
    semantic_schema="path/to/semantic-schemas/schemas/dataset/timeseries/CSVW/",
).run("my_file.TXT").graph
```

`MappingParser.from_profile(x)` and `MappingParser(x)` are the same. A name
is looked up among the built-in profiles when no file with that path exists.

---

## Profile reference

An example profile with every field (the built-in
`tensile_test/zwick_testxpert3_de` is similar):

```yaml
name:        my_use_case/my_machine_de           # identifier, used in messages
description: My machine export (de), header on line 21, units row
format:      My machine TXT (de)                 # written to the dataset's format field

file:
  separator: "\t"          # column separator
  decimal:   "."           # decimal mark of the numbers
  encoding:  auto          # auto, or a codec such as latin-1
  header:
    skip_rows: 20          # EITHER: number of lines above the column header
    # marker: Kanalbelegung  # OR: text on a line shortly above the header
  units_row: true          # a line with units follows the column header

columns:                   # key = column header exactly as in the file
  Standardkraft:
    quantity_kind: Force   # QUDT quantity kind
    unit: N                # unit of the values
  Standardweg:
    class: https://w3id.org/pmd/tto/TTO_0000005   # ontology class of what is measured
    quantity_kind: Displacement
    unit: mm
  Dehnung:
    quantity_kind: Strain
    unit_from_file: true   # take the unit from the file's units row

options:
  column_names: original   # original, or local_name
  strict: false            # true: error if a listed column is missing
```

### Top-level fields

| Field | Required | Default | Meaning |
|---|---|---|---|
| `name` | no | file path | Identifier shown in warnings and errors. For built-in profiles it equals the path under `profiles/` without `.yaml`. |
| `description` | no | none | One line for humans: instrument, language, what makes the layout special. Not used by the parser. |
| `format` | no | none | Instrument file format. Written to the dataset's `format` field (`dcterms:format`). |
| `file` | no | see below | How to read the file. |
| `columns` | no | none | What each column measures. Without it, the DataFrame is read but no column is described. |
| `options` | no | see below | Parser behaviour. |

### `file`: how to read the file

| Field | Default | Allowed values | Meaning |
|---|---|---|---|
| `separator` | `"\t"` (tab) | any single character, e.g. `"\t"`, `";"`, `","` | Column separator. Quoted fields are handled. |
| `decimal` | `"."` | `"."` or `","` | Decimal mark of the numbers. |
| `encoding` | `auto` | `auto` or a Python codec name (`utf-8`, `latin-1`, ...) | `auto` tries UTF-8 (with or without BOM) and falls back to Latin-1. |
| `header.skip_rows` | `0` | integer ≥ 0 | Number of lines above the column header. Blank lines count. Use for files whose header is always on the same line. |
| `header.marker` | none | text | The column header is the first non-empty line after the first line that contains this text. Use for files with a header block of varying length. |
| `units_row` | `false` | `true`, `false` | `true` if the line right after the column header holds the units. That line is not read as data. |

Give either `skip_rows` or `marker`. If you give neither, the first line is
the column header. Empty columns caused by trailing separators are dropped.

### `columns`: what each column measures

Each key is a column header **exactly as it appears in the file**
(surrounding spaces are ignored). Columns you do not list stay in the
DataFrame but are not described in the graph.

| Field | Meaning | Accepted values | Written to (schema `dataset/timeseries/CSVW`) |
|---|---|---|---|
| `quantity_kind` | The kind of quantity (force, length, time, ...) | a [QUDT quantity kind](http://qudt.org/vocab/quantitykind/) local name (`Force`, `Length`, `Time`, `Strain`, `Displacement`, `ThermodynamicTemperature`, ...) or a full IRI | `qudt:hasQuantityKind` on the column |
| `unit` | Unit of the values | a unit alias (see below), a [QUDT unit](http://qudt.org/vocab/unit/) local name (`MilliM`, `KiloN`, `MegaPA`) or a full IRI | `qudt:hasUnit` on the column |
| `unit_from_file` | Take the unit from the file's units row instead | `true` (needs `units_row: true`) | `qudt:hasUnit` on the column |
| `class` | Ontology class of the property the column is about, when one exists (e.g. TTO crosshead separation) | a full class IRI | the column `obo:IAO_0000136` (is about) a node of this class |

All fields are optional. A good column entry has at least a quantity kind
and a unit. Add `class` when a domain ontology (TTO, PMDCo, EMMO, ...) has a
class for exactly what the column measures.

**Unit aliases.** These short forms are resolved to QUDT units: `m`, `cm`,
`mm`, `µm` / `um`, `m/s`, `mm/s`, `mm/min`, `N`, `kN`, `mN`, `Pa`, `kPa`,
`MPa`, `GPa`, `bar`, `mbar`, `s`, `min`, `h`, `°C`, `K`, `kg`, `g`, `%`,
`J`, `kJ`, `W`, `kW`, `Nm` / `N·m`. For anything else use the QUDT local
name or the full IRI. A unit that cannot be resolved is an error when the
profile is loaded.

**Checks against the file.** When the file has a units row and the profile
gives a `unit`, the parser warns if they disagree (for example `kN` in the
file, `N` in the profile). This catches profiles reused for a slightly
different export.

**Normalisation.** `https://qudt.org/...` IRIs are rewritten to the canonical
`http://qudt.org/...`. Quantity kind local names are **not** checked against
QUDT, so spell them exactly as on the QUDT page.

### `options`

| Field | Default | Meaning |
|---|---|---|
| `column_names` | `original` | `original` keeps the file's column headers. `local_name` renames each described column to the local name of its `class` (or quantity kind), e.g. `TTO_0000005`; clashes get the original header appended. |
| `strict` | `false` | `false`: a listed column missing from the file is a warning. `true`: it is an error. |

### What the parser produces

`parse()` returns a `ParseResult` with:

| Field | Content |
|---|---|
| `timeseries` | DataFrame with every column of the file (renamed if `column_names: local_name`) |
| `simplified_json` | `dataset_name` (file name without extension), `source_file` (file name), `format` (from the profile), `columns` (one entry per described column: `name`, `quantity_kind`, `unit_iri`, `property_iri`) |
| `column_iris`, `column_units` | The same annotations as dictionaries, for code that needs them |

`simplified_json` is the input of the
[`dataset/timeseries/CSVW`](https://github.com/semantic-dataspace/semantic-schemas/tree/main/schemas/dataset/timeseries/CSVW)
schema. To add fields the file does not contain, such as a `description`
or a `created` date, pass them to the `Transformer`:
`transformer.run("my_file.TXT", description="...", created="2026-01-31")`.

---

## Writing a profile, step by step

1. **Open the file in a text editor** (not a spreadsheet program, which hides
   separators and encodings). Note:
   - the line number of the column header (count from 1);
   - whether that line number is always the same, or depends on the header
     block above it;
   - the separator and the decimal mark;
   - whether a units row follows the header.
2. **Start from the closest built-in profile** (`list_profiles()`), or from
   the [template](#template) below.
3. **Fill in `file`.**
   - Same line every time: `skip_rows` = header line number − 1.
   - Varying header block: `marker` = a text on a line above the header that
     every file has (for example `Kanalbelegung`).
4. **Describe the columns.** Copy each header exactly. Give each a
   `quantity_kind` and a `unit` (or `unit_from_file: true`). Add a `class`
   where a domain ontology has one.
5. **Test it:**

   ```python
   import warnings
   warnings.simplefilter("error")          # turn profile warnings into errors
   r = MappingParser.from_profile("my_profile.yaml").parse("my_file.TXT")
   print(r.timeseries.head())              # numbers read correctly?
   print(r.timeseries.dtypes)              # all float64, nothing read as text?
   print(r.simplified_json["columns"])     # every column described?
   ```

6. **Validate the RDF** with the schema's SHACL shapes, as shown in the
   [notebook](5_timeseries-datasets.ipynb).

### Template

```yaml
name:        <use_case>/<source>
description: <instrument> export (<language>), <what is special about the layout>
format:      <instrument> <file type> (<language>)

file:
  separator: "\t"
  decimal:   "."
  encoding:  auto
  header:
    skip_rows: 0
  units_row: false

columns:
  <column header as in the file>:
    quantity_kind: <QUDT quantity kind>
    unit: <unit>
```

---

## Built-in profiles

Built-in profiles ship with the package in
`src/semantic_transformers/profiles/<use_case>/<source>.yaml`.

| Profile | Source |
|---|---|
| `tensile_test/zwick_testxpert3_de` | ZwickRoell testXpert III export (de), 20 header rows + units row |
| `tensile_test/zwick_legacy_de` | ZwickRoell legacy export (de), header after `Kanalbelegung`, comma decimal |
| `tensile_test/zwick_en_semicolon` | ZwickRoell export (en), semicolon separated |
| `nanoindentation/anton_paar_nht_en` | Anton Paar NHT individual indent file (en), table after `Measured values`, comma decimal; used by `AntonPaarNHTIndentParser` |

**Naming.** `<use_case>` is the kind of measurement (`tensile_test`,
`nanoindentation`, ...). `<source>` names the instrument or software and
the layout (language, separator, generation), in lowercase with
underscores. Never use the name of a person, partner, project or lab: the
repository is public.

**Adding a built-in profile** (open a merge request with all three):

1. the profile, with `name` equal to its path without `.yaml`;
2. a **synthetic** example file in `tests/data/example_<source>.txt`: the
   real layout (header block, separator, encoding, line endings) with
   placeholder metadata and invented numbers, never real measurement data;
3. an entry in `BUILTIN_EXAMPLES` in `tests/test_mapping_parser.py`. The
   tests then parse the example without warnings and run it through the
   `Transformer`.

---

## For AI assistants

Rules for an AI assistant (chatbot, coding agent) that writes or reviews a
profile for a user.

**Ask the user for:**

- the first 30 lines of a real file, opened as text (copied, or the file
  itself), and whether all their files have the header on the same line;
- what each column measures, if the header does not make it clear.

**Do:**

- Read the layout from the actual file lines: count the lines above the
  column header for `skip_rows`, check the separator (tab, `;`, `,`) and the
  decimal mark in the data lines.
- Copy column headers character for character, including units in
  brackets, umlauts and spaces inside the name.
- Prefer `marker` over `skip_rows` when the header block can vary in length
  (free-text comments, optional lines).
- Use a QUDT quantity kind and unit for every described column. Use the
  unit aliases above or exact QUDT local names.
- Use `unit_from_file: true` when the file has a units row and the unit
  might differ between files.
- Add `class` only with an IRI you have verified in the ontology (TTO,
  PMDCo, EMMO, ...). Leave it out rather than guess.
- Give the test snippet from step 5 and ask the user to run it.

**Don't:**

- Don't invent IRIs, QUDT names or unit aliases. If unsure, say so and leave
  the field out.
- Don't use a QUDT quantity kind as `class`. Quantity kinds go into
  `quantity_kind`.
- Don't add fields that are not in this reference; they are ignored
  silently.
- Don't expect metadata from the header block (specimen, test speed) to be
  read; profiles describe columns only. Point the user to
  [Adding a parser](2_adding-a-parser.md) if they need it.
- Don't put real data, or names of people, partners or projects, into
  built-in profiles or example files.

---

## Further reading

- [Time-series datasets notebook](5_timeseries-datasets.ipynb): file → profile → RDF → SHACL → SPARQL → DSMS
- [Adding a parser](2_adding-a-parser.md): when a profile is not enough; "Who writes the column descriptions"
- [semantic-schemas `dataset/timeseries/CSVW`][csvw-schema]: the target schema and its graph pattern

[csvw-schema]: https://github.com/semantic-dataspace/semantic-schemas/tree/main/schemas/dataset/timeseries/CSVW
