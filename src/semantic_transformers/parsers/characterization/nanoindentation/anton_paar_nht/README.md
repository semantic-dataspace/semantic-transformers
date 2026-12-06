# Parser: Anton Paar NHT (nanoindentation)

Reads an Anton Paar NHT individual indent file (TXT export) and produces a
`ParseResult` ready to be fed into a `Transformer`.

| Parser | Input | Target schema |
|---|---|---|
| `AntonPaarNHTIndentParser` | One individual indent file | `characterization/nanoindentation/PMDCo` |

A parser for a whole session (a folder of indent files or a combined session
file, for `characterization/nanoindentation/PMDCo`) will be added together
with that schema.

## Schema compatibility

| Parser | Schema | Version | Tested |
|---|---|---|---|
| `AntonPaarNHTIndentParser` | `characterization/nanoindentation/PMDCo` | **0.1.0** | 2026-12-05 |

Update the version and date here whenever you re-test against a newer schema release.
For the full compatibility history see [CHANGELOG.md](CHANGELOG.md).

## Supported instruments

| Brand | Models | Software | Export format |
|---|---|---|---|
| Anton Paar | NHT³ | Anton Paar indentation software (version not recorded) | Text (.TXT), tab-separated, comma decimal, UTF-8 with Latin-1 fallback |

## File format

**Individual indent file** (one file per indent, from the `individual files/`
export folder; the indent number is read from a file name ending in
`#NNN.TXT`):

| Part | Content |
|---|---|
| Header block | `NHT S/N`, `Date:` and `Time:`, stage position (`X position: … mm`, also Y, Z), control mode, `Method`, `Max depth`, `Acquisition rate`, `Pause` and other settings |
| Results | One line per result, e.g. `HIT = 1,45 GPa`; `RIT` as `RIT a/b/c = value` |
| `Measured values` | Marker line, then the column header (`Time`, `Pd`, `Fn`, `FnRef`, `SegmentID`), a units row, and tab-separated data rows |

`SegmentID` in the data marks the phase of the indent: 0 approach,
1 initiation, 2 loading, 3 hold at peak, 4 unloading, 5 retraction.

## Locale variants

| Locale | Mapping profile | Labels |
|---|---|---|
| English (default) | `nanoindentation/anton_paar_nht_en` | English (`Measured values`, `Time`, `Pd`, `Fn`, `FnRef`, `SegmentID`) |

The parser reads the header block and the results itself and hands the
load-displacement table to `MappingParser` with the mapping profile
[`nanoindentation/anton_paar_nht_en`](../../../../profiles/nanoindentation/anton_paar_nht_en.yaml).
The profile gives the table layout and, for each column, its ontology class,
QUDT quantity kind and QUDT unit (see
[Mapping profiles](../../../../../../docs/4_mapping-profiles.md)). To use
another profile, pass its name, a YAML path or a dict:

```python
AntonPaarNHTIndentParser("my_profile.yaml")
```

Only the English export has been seen so far. For another export language,
add a profile. The header labels (`Date:`, `X position`, `Max depth`, …) are
read with English patterns in [parser.py](parser.py), so a language that
also translates these would need changes there too.

## Mapped metadata fields

| Exported value | Simplified JSON field | Notes |
|---|---|---|
| `#NNN` in the file name | `indent_index`, `test_name` | `test_name` is `Indent #NNN`; can be overridden in `Transformer.run()` |
| none | `format` | always `Anton Paar NHT TXT` |
| `Date:` and `Time:` | `test_date` | `DD.MM.YYYY HH:MM:SS` → ISO 8601 |
| `X position`, `Y position` | `x_position`, `y_position` | mm; not written to RDF (see Known limitations) |
| Warning lines (`hc out of …`, `Warning …`) | `analysis_warnings` | joined with line breaks |
| `HIT`, `EIT`, `E*`, `Er`, `HVIT`, `Fmax`, `hmax`, `S`, `hc`, `hr`, `hp`, `Ap`, `Welast`, `Wplast`, `Wtotal`, `nIT`, `RIT`, `m`, `Epsilon`, `R2` | `results[]` (`name`, `value`, `unit`) | only results present in the file; names and units see the next section |
| `Time`, `Pd`, `Fn`, `FnRef`, `SegmentID` columns | `columns[]` | from the mapping profile, see the next section |

`specimen_iri` is not in the file; pass it to `Transformer.run()`.

## Result names and units

Result names follow ISO 14577 and match the result classes of the DSMS
nanoindentation vocabulary used by `characterization/nanoindentation/PMDCo`:

| Exported | Result name | Meaning |
|---|---|---|
| `EIT` | `Indentation Modulus EIT` | indentation modulus of the test piece |
| `E*` | `Plane Strain Modulus E*` | EIT / (1 - νs²), νs the Poisson's ratio of the test piece |
| `Er` | `Reduced Modulus Er` | combined modulus of indenter and test piece in contact |

The unit is taken from the result line of the file (`S = 0,123 mN/µm` gives
`mN/um`; `µ` becomes `u`, `²` becomes `2`). A unit the schema does not know
is passed on as written, so input validation reports it. Only when the file
gives no unit, the parser uses the usual one: GPa for moduli and hardness,
mN, µm, `mN/um` for `S`, `um2` for `Ap`, µJ, % or `-`.

## Mapped time-series columns

From the mapping profile `nanoindentation/anton_paar_nht_en`. Ontology
classes come from the EMMO nanoindentation domain
(`https://w3id.org/emmo/domain/nanoindentation#`).

| Column | Meaning | Ontology class | Quantity kind (QUDT) | Unit (QUDT) |
|---|---|---|---|---|
| `Time` | time | EMMO | `Time` | `SEC` |
| `Pd` | penetration depth | EMMO | `Length` | `MicroM` |
| `Fn` | normal force | EMMO | `Force` | `MilliN` |
| `FnRef` | reference normal force | none (no verified class) | `Force` | `MilliN` |
| `SegmentID` | phase of the indent | EMMO | none | `UNITLESS` |

The DataFrame keeps the file's column names. The indent parser writes these
descriptions into `simplified_json["columns"]`; the
`characterization/nanoindentation/PMDCo` transform turns them into the CSVW
column model of the indentation's load-displacement dataset, and the `Transformer` adds no column descriptions of its own (see
[Who writes the column descriptions](../../../../../../docs/2_adding-a-parser.md#who-writes-the-column-descriptions)).

## Quick start

```python
from pathlib import Path
from semantic_transformers import Transformer
from semantic_transformers.parsers.characterization.nanoindentation.anton_paar_nht import (
    AntonPaarNHTIndentParser,
)

transformer = Transformer(
    parser          = AntonPaarNHTIndentParser(),
    semantic_schema = Path("semantic-schemas/schemas/characterization/nanoindentation/PMDCo/"),
)
result = transformer.run(
    "Indent #001.TXT",
    base         = "https://example.org/",
    specimen_iri = "https://example.org/specimens/specimen-1",
)
print(result.graph.serialize(format="turtle"))
result.dataframe          # load-displacement data (Time, Pd, Fn, FnRef, SegmentID)
```

The parent experiment (session) is linked as a DSMS linked k-item, not as a
schema field.

## Known limitations

- **Stage position.** `x_position` and `y_position` are emitted but not
  written to RDF by `characterization/nanoindentation/PMDCo` 0.1.0 (no agreed
  PMDCo pattern yet).
