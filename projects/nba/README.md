# nba-monte-carlo

The second project, used to see whether lineage tuned on Tuva holds up on SQL written by someone else. [nba-monte-carlo](https://github.com/matsonj/nba-monte-carlo) simulates NBA and NFL seasons. It is published under the MIT License, copied in [LICENSE](LICENSE).

| | |
|---|---|
| Commit | `181dc0b83657217508c292eea8cc990af108d9fe` (14 December 2026) |
| Built with | dbt-core 1.12.8, dbt-duckdb 1.12.0, dbt_utils 1.1.1 |
| Models | 68: 64 in SQL and 4 in Python, which have no SQL to trace |
| Compiled SQL | 2,150 lines |

It differs from Tuva in ways that matter here: it reads CSV files directly, relies on DuckDB shorthand such as `group by all`, `from` before `select` and aliases reused in the same `select`, and declares columns for only 12 of its 81 models and sources.

## Files

- `manifest.json.gz`: dbt's manifest after a full build on DuckDB, with every model's source and compiled SQL.
- `warehouse_columns.csv`: the columns DuckDB reports for each model and each CSV file. The parser never reads it.
- `build.sh`: rebuilds both from the public source, with `../export.py`.

## What was changed

- The project downloads this season's games from two public sports APIs. The build writes one made-up game to each file instead, because only the columns matter.
- It simulates 10 seasons instead of 10,000. The number appears in the SQL of the models that generate scenarios.
- Macros, docs, disabled nodes, timestamps and local paths were removed from the manifest.
