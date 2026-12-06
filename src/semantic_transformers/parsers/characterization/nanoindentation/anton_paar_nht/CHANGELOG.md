# Schema compatibility: Anton Paar NHT parsers

For the full parser version history see the
[package-level CHANGELOG](../../../../../../CHANGELOG.md).

| Parser version | Parser | Compatible schema version | Notes |
|---|---|---|---|
| Unreleased | `AntonPaarNHTIndentParser` | `characterization/nanoindentation/PMDCo` **0.1.0** | Emits `columns` (name, EMMO class, QUDT quantity kind, QUDT unit) for the CSVW column model; the schema's transform writes them. The table is read with the mapping profile `nanoindentation/anton_paar_nht_en`; DataFrame columns keep the file's names (`Time`, `Pd`, `Fn`, `FnRef`, `SegmentID`). Result names follow ISO 14577 (`Indentation Modulus EIT`, `Plane Strain Modulus E*`, `Reduced Modulus Er`); units are read from the file |
