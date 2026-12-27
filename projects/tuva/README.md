# Tuva Core

The dbt project the lineage is measured on. [Tuva Core](https://github.com/tuva-health/tuva) turns healthcare claims and clinical records into one data model. It is published under the Apache License 2.0, copied in [LICENSE](LICENSE).

| | |
|---|---|
| Commit | `369a52d10294cd3cbb3b9041baf089fb6121f0fe` (23 December 2026) |
| Built with | dbt-core 1.12.8, dbt-duckdb 1.12.0, dbt_utils 1.4.2 |
| Models | 309: 293 in Tuva Core, 16 in its test project that map seeds to Core's inputs |
| Compiled SQL | 26,528 lines |

## Files

- `manifest.json.gz`: dbt's manifest after a full build on DuckDB, with every model's source and compiled SQL.
- `warehouse_columns.csv`: the columns DuckDB reports for each seed and model. The parser never reads it. It is there to check the parser's column lists against.
- `build.sh`, `skip_seed_rows.sql`: rebuild both from Tuva's public source, with `../export.py`.

## What was changed

- The seed tables are empty. Tuva fills them from public storage, and lineage needs only their columns. Its terminology tables, such as SNOMED and LOINC, are not in this repository.
- The run time Tuva stamps on every row is fixed, so a rebuild gives the same SQL. The one exception is `metadata__tuva_invocations`, which logs its own run.
- Data quality and parity models are off, which is Tuva's own setting for its test build.
- Macros, docs, disabled nodes, timestamps and local paths were removed from the manifest. The SQL is untouched.
