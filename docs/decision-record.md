# ADR-001: Trace columns from compiled SQL with a deterministic parser, and publish how often it is right

Status: Accepted, 2026-12-26

## Context

In a large dbt project, three questions take too long to answer: where a column comes from, what breaks if it changes, and which tables end up holding personal data. The model graph dbt draws is too coarse for all three, because it says which tables are connected and not which columns.

Column lineage itself is no longer rare. dbt v2 can produce it locally, and dbt-colibri, under an MIT licence, draws it from a project's manifest. Three gaps remain. [dbt's docs](https://docs.getdbt.com/docs/collaborate/column-level-lineage) say its column lineage reflects `select` statements only, so a column used only in a `where` clause looks safe to drop when it is not. The documentation read for this design gives no figure for how often either tool is right. And neither describes flags for personal data reaching marts or for joins that can multiply rows.

## Decision

1. **The input is a compiled manifest, and the tool never runs dbt.** It reads `manifest.json` from `dbt compile` or `dbt build`. A manifest from `dbt parse` holds no compiled SQL, so it is refused with the command to run instead. So is a manifest schema version that has not been tested. The first supported version is v12.
2. **Parsing is deterministic and uses no model.** sqlglot parses each model's compiled SQL in the project's own dialect and ties every column name to its table. Models are read in dependency order, so one model's output columns become the known columns of the next, and `select *` is expanded without a warehouse. Seeds and sources start from the columns the project declares.
3. **Every edge has a kind.** The walk over the parsed SQL is this project's own code, because sqlglot's lineage function does not separate them.

   | Kind | Meaning | Example |
   |---|---|---|
   | Value | The source value is in the output, unchanged or transformed | `coalesce(o.total, 0) as total` |
   | Condition | The column steers the output but its value is not in it | the test in `case when`, a window's `partition by` |
   | Row | The column decides which rows exist or how they are grouped | `join on`, `where`, `having`, `qualify`, `group by` |

   Row edges attach to the model, not to each of its columns, or every filter would connect to everything. Impact follows all three kinds. Personal data follows value edges only.
4. **What cannot be resolved is shown, never dropped.** Every output column is resolved, partial or unresolved, with a reason: undeclared source columns, an ambiguous name, a Python model, SQL the parser rejects, or a construct whose columns depend on data. An impact answer that passes through one says it may be incomplete, and by how many columns.
5. **Edges keep their line numbers.** Each edge records the line of compiled SQL it came from, because compiled SQL is what ran.
6. **Three risk flags, each a rule that can be read.** Personal data in a mart: a column is labelled from the project's own tags first, then from a list of names, and the label follows value edges; it becomes "pseudonymised" after a hash, "derived" after a calculation, and stops at a count. Model without tests: none at all, or a mart with no uniqueness test. Fan-out join: the joined side's key is not shown to be unique by a test, a `group by`, a `distinct` or a `row_number() = 1` filter. A mart is a model that matches the paths the user gives. With none given, it is a model in a `marts` folder, or, in a project that has no such folder, a model that no other model reads.
7. **Claude only explains.** It gets one model's compiled SQL with line numbers, plus the resolved edges, and returns statements with the lines each rests on. The lines that say which table a short name stands for are looked up from the parsed query and added. A statement is shown only if every name in it is in its lines or the edges, and a second call that sees nothing else says the lines support it. Nothing Claude writes changes the graph or a flag. All model spend for the project is capped at $1, on Claude Haiku 5.5.
8. **The browser demo runs the same Python**, through Pyodide, so there is no second parser to keep in step. A visitor's manifest stays in the tab. Explanations are recorded runs, labelled with model and date.
9. **The demo opens on three everyday questions, not on a table picker.** Someone who has never seen the project can't choose a column in it. Each stop on those routes has a plain name and a sentence written by hand from its SQL, and the page says so. The routes come from the tracer when the page is built, and a test checks that the browser finds the same ones.
10. **Tuva Core is the main test project.** It is Apache 2.0, builds on DuckDB with no paid warehouse, and is a healthcare model, so personal data is a real question in it. nba-monte-carlo (MIT) is the transfer check: it is never tuned on, and it declares no columns on its sources.

## Alternatives rejected

| Option | Why not |
|---|---|
| Ask Claude to extract the lineage | A wrong edge would look the same as a right one. |
| Use sqlglot's lineage function as it is | Without table columns it returns `*` as the origin of every starred column, and it reports a `case when` test as if it were a value. It is a baseline to beat. |
| Require `catalog.json` | It needs the models built in a warehouse first. |
| Build on dbt v2's own lineage | It leaves out joins and filters, and needs strict static analysis. It is a second baseline if it accepts Tuva. |
| The API's own citations for explanations | Haiku wove pieces of SQL into its sentences and cited too few lines: 64% of claims held up, against 74% when it returns statements and line numbers as data. |
| Show every statement and mark the doubtful ones | About one in seven was not supported by its lines, and a reader would have to check each mark. |
| Hide columns that cannot be traced | A missing edge reads as "nothing depends on this". |
| Rewrite the parser in JavaScript for the demo | Two parsers drift apart. |
| dbt's jaffle-shop, MRR and attribution example projects | None has a licence file, so their SQL cannot be republished. |

## Consequences

- The tool is only as good as the compiled SQL. An incremental model is read in whichever branch was compiled, and a table name written by hand instead of with `ref` matches only if it equals a known relation.
- Lineage stops at the edge of dbt. A dashboard appears only if the project declares it as an exposure, and then only at table level.
- Detecting personal data by name misses a column called `field_7`. The project's own tags always win.
- Claude Haiku 5.5 judges explanations that Haiku 5.5 wrote. It turns down some statements that are right, so an explanation can lose a useful one, and the output says how many were left out. The score comes from a separate Claude agent that reads what is shown. That is still one maker's models checking each other, and no person reads the claims.
- Loading the parser in the browser costs about 7 MB, so the page loads it only when asked. It then traces Tuva's 309 models in about 3 seconds.
