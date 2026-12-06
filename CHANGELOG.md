# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- A release tag now also creates the GitHub release, with the version's
  section of this changelog and the merged pull requests as notes, and the
  built files attached. Release branches (`release/*`) build the package as a
  check. See "Releasing" in CONTRIBUTING.md.

## [0.5.0] - 2026-12-06

### Added

- **`MappingParser`**: profile-driven parser for delimited time-series files.
  Emits the simplified input of the `dataset/timeseries/CSVW` semantic schema
  (column name, ontology class, QUDT quantity kind, QUDT unit), so any file
  with a profile goes through `Transformer` → schema → SHACL. Supports a
  fixed header row (`skip_rows`) or a marker line, units rows, comma decimals,
  `encoding: auto` (UTF-8 with Latin-1 fallback) and `unit_from_file`, and
  warns when a profile unit disagrees with the file's units row.
  `MappingParser.from_manifest_config()` accepts the `dataset_parser` blocks
  and JSON column mappings of existing `pipeline_manifest.json`
  pipelines unchanged.
- **Anton Paar NHT indent parser** (`AntonPaarNHTIndentParser`): emits
  `columns` (name, EMMO class, QUDT quantity kind, QUDT unit) so
  `characterization/nanoindentation/PMDCo` 0.1.0 writes the CSVW column
  model of the indentation's load-displacement dataset. The
  load-displacement table is now read by `MappingParser` with the new
  built-in profile `nanoindentation/anton_paar_nht_en`; another profile can
  be passed to the parser. DataFrame columns keep the file's names (`Time`,
  `Pd`, `Fn`, `FnRef`, `SegmentID`); `COLUMN_IRIS`, `COLUMN_UNITS` and the
  parser's own table reader were removed. Parser README and schema
  compatibility table added. The session parser
  (`AntonPaarNHTSessionParser`, `parse_individual_directory`,
  `parse_combined_file`) was removed: it was untested and did not fit
  `characterization/nanoindentation/PMDCo`; it returns with that schema.
  Result names follow ISO 14577: `EIT` is the `Indentation Modulus EIT`,
  `E*` the `Plane Strain Modulus E*` and `Er` the `Reduced Modulus Er`
  (were `Elastic Modulus EIT`, `Reduced Modulus E*` and
  `Indentation Modulus Er`). Result units are read from the file; `S` and
  `Ap` default to `mN/um` and `um2` (were `-`).
- **Mapping profiles** in `semantic_transformers/profiles/` (shipped as
  package data), listed by `list_profiles()`: `tensile_test/zwick_testxpert3_de`,
  `tensile_test/zwick_legacy_de`, `tensile_test/zwick_en_semicolon`,
  `nanoindentation/anton_paar_nht_en`.
- `docs/2_adding-a-parser.md`: new parsers read their table with a mapping
  profile instead of a `<lang>/column_mapping.json`.
- `docs/4_mapping-profiles.md`: reference for mapping profiles (when to use
  a profile, a parser or `QuickMapper`; every field; writing a profile step by
  step; naming and adding built-in profiles; rules for AI assistants).
- `docs/5_timeseries-datasets.ipynb`: walkthrough from a file to validated
  RDF, a SPARQL query across two file layouts, writing a profile, DSMS upload.
- `no-local-paths` pre-commit hook: rejects absolute local paths (home
  directories, temporary and system folders, Windows drive paths) and
  `file://` IRIs in any text file, including notebook outputs. CI now runs
  all pre-commit hooks (new `lint` job in `.github/workflows/ci.yml`).

### Changed

- **`Transformer`**: no longer adds its time-series column descriptors when the
  schema's transform has already written column nodes (nodes typed with the
  pattern's `column_type`, default `csvw:Column`). Columns were otherwise
  described twice for schemas such as `dataset/timeseries/CSVW`, which write
  them in their own transform. Detected automatically; schemas need no
  setting. An INFO message is logged when the step is skipped. See
  "Who writes the column descriptions" in `docs/2_adding-a-parser.md`.
- **`Transformer`**: reads `specs/schema.oold.generated.json` instead of
  `specs/schema.oold.yaml` for `semantic_schema=` folders, for local paths
  (if the file exists) and for GitHub URLs (falling back to the YAML on
  HTTP 404). The generated file contains the `@context` merged from all
  parent schemas, so CURIEs defined in a parent schema now resolve.
- **testxpert_iii schema compatibility table** updated to reflect the
  `semantic-schemas` v0.6.0 release: schema versions reset to `0.1.0`
  (SemVer 0.x pre-release convention), and `characterization/tensile-test/PMDCo`
  added as a second compatible schema alongside TTO.

### Fixed

- `Transformer` and `QuickMapper` get the default graph of an
  `rdflib.Dataset` through one helper that works with every rdflib
  version: `default_graph` on rdflib 7.1 and newer, `default_context` on
  older versions (where `default_graph` does not exist; on newer versions
  `default_context` is deprecated).

## [0.4.0] - 2026-04-24

### Added

- `QuickMapper` — `unit_from_file: true` on a **column** annotation: reads the
  unit string from the file's units row (the row that `skip_after_header` skips)
  and resolves it to a QUDT IRI automatically.  Resolved and unresolved results
  are included in `result.oold_doc["unit_resolutions"]`.
- `QuickMapper`: column `unit:` plain strings (e.g. `"mm"`, `"N"`, `"s"`, `"%"`)
  are now automatically resolved to QUDT IRIs using the same built-in alias table.
  Full IRIs are passed through unchanged.
- `QuickMapper`: column descriptors are now created for every annotated column —
  not only columns that have an `iri` key.  A column with only a `unit` annotation
  still gets a `csvw:Column` node in the graph with an `obo:IAO_0000039` unit triple.
- `QuickMapper`: metadata `unit:` plain strings are auto-resolved to QUDT IRIs
  before the triple is written (e.g. `unit: "°C"` → `obo:IAO_0000039 uqudt:DEG_C`).

### Changed

- **`Transformer._add_timeseries_nodes`**: time-series descriptor pattern
  (`container_type`, `column_predicate`, `column_type`, `unit_predicate`, …) is now
  read from the schema's `timeseries_pattern` block rather than being hardcoded.
  Schemas that add a `timeseries_pattern` key control how the library serialises
  column descriptors; the default pattern uses `csvw:Table` / `csvw:Column` /
  `obo:IAO_0000039` — matching the TTO/PMDCo3 S355 reference dataset.
- **`QuickMapper`**: column descriptor pattern (`column_predicate`, `column_type`,
  `column_name_predicate`, `unit_predicate`) is now read from the mapping config's
  optional `column_pattern` key; defaults to the same csvw / `obo:IAO_0000039`
  pattern as the Transformer.  The previous default (`dcat:Dataset` root type,
  `qudt:hasUnit` unit predicate) is no longer emitted.
- **`QuickMapper`**: `result.oold_doc["unit_resolutions"]` and `result.oold_doc["metadata"][…]["unit"]`
  now store the resolved QUDT IRI when `unit_column: true` resolves successfully,
  rather than the raw unit string from the file.
- **`ParseResult.column_iris`** type widened from `dict[str, str]` to
  `dict[str, str | None]`.  Parsers that map a column to an ontology class may now
  emit `None` for columns that have no applicable class.
- **`unit_column: true`** renamed to **`unit_from_file: true`** in mapping configs
  (both metadata fields and, new in this release, column annotations).  The old key
  name is no longer recognised; update existing YAML configs accordingly.
- **TestXpertIII parser** (`testxpert_iii/parser.py`): `column_iris` now emits
  `None` for `Prüfzeit` and `Standardkraft` (no TTO v3 class); full TTO v3.0.0
  numeric IRIs for `Dehnung` (`TTO_0000004`), `Standardweg` (`TTO_0000005`),
  `Breitenänderung` (`TTO_0000011`), `Traversenweg absolut` (`TTO_0000013`).

### Fixed

- **`column_mapping.json`** (testXpert III / de): `Dehnung` unit corrected from
  `MilliM` to `PERCENT` — the example file's units row reports `%` for this column,
  and TTO `TTO_0000004` (elongation) is a dimensionless ratio expressed in percent.
  All TTO class references updated from v2 human-readable IRIs to TTO v3.0.0
  numeric IRIs or `null` where no v3 class exists.
- **QuickMapper quickstart notebook** (`docs/3_quickstart-mapping.ipynb`):
  column annotations updated to TTO v3.0.0 numeric IRIs; plain-string units used
  throughout to demonstrate automatic unit resolution; root type updated from
  `dcat:Dataset` to `csvw:Table` in the description cell.

### Migration

Consumers reading `result.column_iris` should guard against `None` values:

```python
iri = result.column_iris.get(col)
cls = iri.rsplit('/', 1)[-1] if iri else '—'
```

Consumers reading `result.oold_doc["metadata"][field]["unit"]` for `unit_column: true`
fields will now receive a QUDT IRI string instead of the raw unit string.

Mapping configs that relied on `dcat:Dataset` as the default root type should set
`root_type: "http://www.w3.org/ns/csvw#Table"` explicitly (or omit `root_type` to
accept the new default).

## [0.3.1] - 2026-04-24

### Fixed

- Notebook cells now print only filenames (`.name`) instead of full absolute
  paths, so committed outputs do not expose the local machine's directory tree
  on GitHub.

## [0.3.0] - 2026-04-24

### Added

- `unit_column: true` now automatically resolves unit strings to QUDT IRIs
  using a built-in lookup table covering common lab units (N, kN, mm, MPa,
  °C, s, %, and ~30 more). Resolved units are stored with `qudt:hasUnit <IRI>`;
  unrecognised strings fall back to `qudt:unit "string"` as before.
- `result.oold_doc["unit_resolutions"]`: dict mapping each file unit string to
  its resolved QUDT IRI, or `null` if no match was found.
- `QuickMapper.run()` prints a resolution summary attributed to the source file
  (e.g. `QuickMapper: unit resolution for 'my_file.TXT': ...`) whenever
  `unit_column: true` fields are present.

### Changed

- `QuickMapper` quickstart notebook: added a "What does a measurement file look
  like?" section; added unit resolution and unrecognised-unit example cells.
- README folder structure updated to reflect the `parser.py` + locale-subfolder
  layout introduced in v0.2.0.
- `docs/1_getting-started.md`: terminology aligned (`skip_rows` comment now
  says "column names row").

## [0.2.0] - 2026-04-24

### Breaking

- `ZwickParser` renamed to `TestXpertIIIParser`; import path changes from
  `semantic_transformers.parsers.characterization.tensile_test.zwick` to
  `semantic_transformers.parsers.characterization.tensile_test.testxpert_iii`.
  Update any existing imports.
- `QuickMapper` metadata field config: the `predicate` key is renamed to
  `property`. Update any existing YAML or dict configs that use `predicate:`.

### Added

- `scripts/run_notebooks.sh` — single entry point to run the test suite,
  validate notebooks, or refresh notebook outputs in-place.

### Changed

- `QuickMapper` quickstart notebook revised: added a conceptual "what does a
  measurement file look like?" section; clarified `skip_rows`,
  `skip_after_header`, and `unit_column`; removed internal variable names
  (`_cwd`, `_candidates`) from the file-path cell; removed em-dash constructions
  throughout.
- `CONTRIBUTING.md` and `docs/1_getting-started.md` updated to reference
  `scripts/run_notebooks.sh` for running tests and refreshing notebooks.

## [0.1.5] - 2026-04-10

### Added (`ZwickParser`)

- `gauge_length` / `gauge_length_unit` — `Messlänge Standardweg` metadata row
  now parsed and emitted as a `pmdco:PMD_0000013` process condition.
- `preload` / `preload_unit` — `Vorkraft` metadata row parsed as a pre-load condition.
- `test_date` — `Datum/Uhrzeit` Excel serial-number date auto-converted to an
  ISO 8601 datetime string via the new `_excel_serial_to_iso()` helper.
- `unit_field_map` parameter — generalises unit-column extraction for any
  metadata label; replaces the hardcoded `strain_rate_label` mechanism.
  `strain_rate_label` is retained for backwards compatibility but is deprecated.

### Added (`TransformResult`)

- `flat_graph` property — returns a `rdflib.Graph` with all triples and namespace
  bindings propagated from the internal `Dataset`. Replaces the repetitive
  `for s, p, o, _ in result.graph.quads(): flat.add(...)` pattern in notebooks.

### Changed

- Namespace bindings in serialised TTL output (`pmdco`, `tto`, `obo`, `qudt`, …)
  are now derived from the schema `@context` and rdflib's built-in namespace
  manager rather than being hard-coded in Python. Adding a prefix to the schema
  YAML is sufficient; no library changes are needed.

### Schema compatibility

- `ZwickParser` is now compatible with `characterization/tensile-test/TTO` **v1.1.0**.
  Remains backwards-compatible with v1.0.0 files (all new fields are optional).

## [0.1.4] - 2026-04-09

### Added

- `base` keyword-only parameter on `Transformer.run()` — pass a custom base
  IRI (e.g. `"https://example.org/"`) to override the schema's `@base` entry
  so all data node IRIs are resolved against your own namespace instead of the
  schema's internal PMDCo test namespace

## [0.1.3] - 2026-04-09

### Fixed

- Moved `parsers/` from repo root into `src/semantic_transformers/parsers/` so
  parsers are included in the wheel and importable after a regular `pip install`
- Renamed `tensile-test/` to `tensile_test/` throughout to produce valid Python
  package identifiers
- Removed the `importlib`-based shim in `src/semantic_transformers/parsers/`
  that only worked with editable installs
- Only `*.json` data files (column mappings) are shipped in the wheel; parser
  `README.md` files are excluded via `package-data`
- Removed duplicate `example_tensile_test.TXT` from the parser folder
  (canonical copy is in `tests/data/`)
- Cleaned up test imports to use the proper package path instead of
  `sys.path` manipulation

## [0.1.2] - 2026-04-09

### Added

- Example tensile test data bundled with ZwickParser
  - `example_tensile_test.TXT` now included in parsers distribution
  - Users can load example files directly from installed package

## [0.1.1] - 2026-04-09

### Added

- Parsers module now included in PyPI distribution
  - Zwick/Roell tensile test parser available via `from semantic_transformers.parsers import ZwickParser`
  - Users can now access sample parsers without requiring GitHub checkout

## [0.1.0] - 2026-04-09

### Added

- Initial public release of semantic-transformers
- Core library components:
  - `Transformer`: Main class for running parsing → JSONata transform → RDF graph pipeline
  - `Parser`: Protocol for implementing custom instrument parsers
  - `ParseResult`: Standard return type for parsers (simplified JSON + DataFrame)
  - `TransformResult`: Pipeline result containing RDF graph and metadata
  - `QuickMapper`: Simple YAML-based mapping system for tabular files without custom parsers

### Parsers

- Characterization parsers:
  - Tensile test parser for Zwick/Roell (testXpert III) instruments
  - Support for both CSV and binary data formats

### Features

- Multi-format file support: CSV, TSV, Excel (.xlsx), Parquet, JSON
- Automatic RDF/Turtle graph generation
- DataFrame export for data inspection
- JSONata transformation templates
- Column mapping to ontology IRIs and units
- Optional dependencies for Excel file handling

### Documentation

- Getting Started Guide (docs/1_getting-started.md)
- Parser Development Guide (docs/2_adding-a-parser.md)
- QuickMapper Quickstart Notebook (docs/3_quickstart-mapping.ipynb)
- Example measurement data (docs/example_measurement.ttl)
- Full API documentation and examples in docstrings

### Tests

- Comprehensive test suite for Transformer, Parser, and QuickMapper classes
- Example data and test fixtures included
- Tests for column mapping and unit conversion

### Dependencies

- pandas
- rdflib
- pyyaml
- jsonata-python
- jsonschema

### Optional Dependencies

- `excel`: openpyxl (for Excel file support)
- `dev`: pytest, nbmake (for development and testing)

### Requirements

- Python 3.10+

## Roadmap

### Planned

- Additional instrument parsers (metallography, microscopy, analysis)
- Streaming support for large data files
- Caching and memoization for repeated transformations
- Web API wrapper for parser services
- Expanded unit conversion and validation
- Database output formats (JSON-LD, RDF-JSON)
