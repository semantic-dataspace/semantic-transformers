# Parser: Anton Paar NHT (nanoindentation)

Reads Anton Paar NHT nanoindentation TXT exports and produces a `ParseResult`
ready to be fed into a `Transformer`. Two parsers:

| Parser | Input | Target schema |
|---|---|---|
| `AntonPaarNHTIndentParser` | One individual indent file | `dataset/nanoindentation/PMDCo` |
| `AntonPaarNHTSessionParser` | A folder of individual files, or a combined session file | `characterization/nanoindentation/PMDCo` |

## Schema compatibility

| Parser | Schema | Version | Tested |
|---|---|---|---|
| `AntonPaarNHTIndentParser` | `dataset/nanoindentation/PMDCo` | **0.2.0** | 2026-12-05 |
| `AntonPaarNHTSessionParser` | `characterization/nanoindentation/PMDCo` | 0.2.0 | 2026-12-05, **fails** (see Known limitations) |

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

**Combined session file**: the same blocks for all indents of a session,
each starting with a line `Indentation`.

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

## Mapped metadata fields (indent parser)

| Exported value | Simplified JSON field | Notes |
|---|---|---|
| `#NNN` in the file name | `indent_index`, `dataset_name` | `dataset_name` is `Indent #NNN`; can be overridden in `Transformer.run()` |
| none | `format` | always `Anton Paar NHT TXT` |
| `Date:` and `Time:` | `timestamp` | `DD.MM.YYYY HH:MM:SS` → ISO 8601 |
| `X position`, `Y position` | `x_position`, `y_position` | mm; not written to RDF (see Known limitations) |
| Warning lines (`hc out of …`, `Warning …`) | `analysis_warnings` | joined with line breaks |
| `HIT`, `EIT`, `E*`, `Er`, `HVIT`, `Fmax`, `hmax`, `S`, `hc`, `hr`, `hp`, `Ap`, `Welast`, `Wplast`, `Wtotal`, `nIT`, `RIT`, `m`, `Epsilon`, `R2` | `results[]` (`name`, `value`, `unit`) | only results present in the file |
| `Time`, `Pd`, `Fn`, `FnRef`, `SegmentID` columns | `columns[]` | from the mapping profile, see the next section |

`specimen_iri` is not in the file; pass it to `Transformer.run()`.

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
`dataset/nanoindentation/PMDCo` transform turns them into the CSVW column
model, and the `Transformer` adds no column descriptions of its own (see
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
    semantic_schema = Path("semantic-schemas/schemas/dataset/nanoindentation/PMDCo/"),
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

- **Session parser does not fit its schema.** `AntonPaarNHTSessionParser`
  emits `max_depth` and `acquisition_rate`, which
  `characterization/nanoindentation/PMDCo` 0.2.0 does not accept, so
  `Transformer.run()` fails input validation. Either the schema gains these
  fields or the parser drops them.
- **Units of two results.** `Contact Stiffness S` and `Projected Contact Area Ap`
  are emitted with unit `-` (unitless). Stiffness is normally a force per
  length (mN/µm) and the area an area (µm²); check against a real export.
- **Stage position.** `x_position` and `y_position` are emitted but not
  written to RDF by `dataset/nanoindentation/PMDCo` 0.2.0 (no agreed PMDCo
  pattern yet).
