# Results history

## Lineage

One row per change to the tracer or the evaluation. Labels were drafted by Claude, and 50 of the 200 were labeled again by a separate Claude agent that saw only the SQL and the rules. The two agree on all 50.

| # | Date | Change | Split | Value links: precision, recall | Condition links: precision, recall | Row links: precision, recall | Silent misses | Kept |
|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-26 | Baseline: sqlglot's lineage function, given the warehouse's real columns | dev | 60% (85/142), 100% (85/85) | not told apart | not covered | not reported | As the baseline |
| 2 | 2026-12-26 | First tracer: its own walk over the parsed SQL, with three kinds of link and no warehouse | dev | 100% (85/85), 100% (85/85) | 100% (79/79), 100% (79/79) | 100% (93/93), 100% (93/93) | 0 of 80 | Yes |
| 3 | 2026-12-26 | A declared column list is no longer taken to be complete, after a flag case showed a star losing columns behind one | dev | 100% (85/85), 100% (85/85) | 100% (79/79), 100% (79/79) | 100% (93/93), 100% (93/93) | 0 of 80 | Yes. Tuva's links do not change |
| 3 | 2026-12-27 | The same tracer, scored once | held-out | 100% (126/126), 100% (126/126) | 100% (105/105), 100% (105/105) | 100% (97/97), 100% (97/97) | 0 of 120 | |
| 1 | 2026-12-27 | The same baseline, scored once | held-out | 59% (126/213), 100% (126/126) | not told apart | not covered | not reported | |
| 3 | 2026-12-27 | The same tracer on nba-monte-carlo, scored once | transfer | 94% (30/32), 71% (30/42) | 100% (26/26), 87% (26/30) | not labeled | 2 of 40 | |
| 4 | 2026-12-27 | The scorer ignores letter case, as DuckDB does. The tracer has not changed | transfer, now dev | 100% (34/34), 81% (34/42) | 100% (26/26), 87% (26/30) | not labeled | 0 of 40 | Yes |
| 5 | 2026-12-27 | Names kept as written. A star followed to the one table an unlisted column can come from. A reused alias answered, but not called complete. Repeated names numbered as DuckDB does | transfer, now dev | 100% (42/42), 100% (42/42) | 100% (30/30), 100% (30/30) | not labeled | 0 of 40 | Yes |
| 5 | 2026-12-27 | The same tracer on 40 fresh columns of nba-monte-carlo, scored once. Row 4 gets 35 of these 40 right | second transfer set | 100% (49/49), 100% (49/49) | 100% (18/18), 100% (18/18) | not labeled | 0 of 40 | |

### The transfer set missed its mark at first

On a project it had never seen, the tracer got 32 of 40 columns right. Over both kinds of link, precision is 97% (56/58) and recall is 78% (56/72), against marks of 90% for each. So Tuva's 100% was partly a fact about Tuva, where nearly every column name is in lower case. Here names mix cases, several models are a bare star over a CSV file, and nothing declares the file's columns.

Of the 8 wrong columns, 6 are marked as not fully traced, which is what the tool is meant to do when it cannot follow something. The other 2 are silent misses: marked as resolved with a link missing. Both name the right column in the wrong letter case (`vistm` for `VisTm`), because the model it comes from was one of those not traced. Together with Tuva that is 2 of 145 held-out columns, exactly at the limit.

### What row 5 does and does not show

The first 40 columns were then used to improve the tracer, so they no longer count as a test. The second 40 were drawn, labeled and fingerprinted before the change was written, and all 40 come out right. They are new columns, but from the same project and often the same models, so this shows that the change works there. It does not show how the tracer would do on a third project. For that, 32 of 40 is still the only first-contact result.

Four of the second 40 are right but not called complete, because nothing in the project says which columns a file has.

One mistake turned up outside the labels, by comparing the traced columns with the ones DuckDB built. When a query outputs the same name twice, the tracer kept one and dropped the other without a word. That comparison now runs on both projects in every pull request.

### How far to trust 100%

A perfect score says less than it seems to. Claude wrote both the drafted labels and the tracer, so a rule misread once would be misread in both places and score as right. The second reading makes a slip in the labels less likely, but it was done by the same kind of model, and no person has checked them.

Two checks do not depend on the labels, and run on every pull request. Every model that is called complete, which is all 309 in Tuva and 59 of 68 in nba-monte-carlo, comes out with exactly the columns, in the order, that DuckDB built. And no link points at a column that does not exist.

Tuva also turned out to be plain SQL. It has no pivot, named window or `group by all`. The first version of the tracer got five such shapes wrong when tests were written for them, and Tuva alone would not have shown it.

### What row 1 shows

Given every table's columns, sqlglot misses no value link. What it cannot do is say how a column is used: on dev, 57 of the 142 links it reports are columns that only steer a value, such as a `partition by` or the test in a `case when`. All 36 it reports for window columns are of that sort.

## Risk flags

Sixty planted issues and 60 look-alikes, half for development. Each cell gives planted issues caught, then false alarms on look-alikes. The pass marks are at least 9 of 10 caught and at most 1 of 10 false alarms, on held-out cases.

| # | Date | Change | Split | Personal data in a mart | Model without tests | Fan-out join |
|---|---|---|---|---|---|---|
| 1 | 2026-12-26 | First rules | dev | 10 of 10, 1 of 10 | 10 of 10, 0 of 10 | 10 of 10, 0 of 10 |
| 2 | 2026-12-26 | Declared column lists no longer taken to be complete | dev | 10 of 10, 0 of 10 | 10 of 10, 0 of 10 | 10 of 10, 0 of 10 |
| 2 | 2026-12-26 | The same rules, scored once | held-out | 10 of 10, 1 of 10 | 10 of 10, 0 of 10 | 10 of 10, 0 of 10 |

All three flags meet their marks. The one held-out false alarm has not been looked into, because fixing it would turn that case into a development case.

Claude wrote the cases and the rules, so the cases may favour what the rules can do. The join cases are the exception: their labels are confirmed by running the SQL, 40 of 40.

### Flags on Tuva as published

The rules raise 568 flags on Tuva when nobody says which models are marts: 344 joins, 211 models without tests and 13 personal columns. Claude read 50 of them, drawn at random, against the SQL and the project's tests. No person has.

- **49 of 50 say something true.** The wrong one was a join to a list made by `select distinct`, whose extra column is always 1. A constant no longer hides the key, and the joins go from 344 to 343.
- **True is not the same as useful.** Of the 32 joins in the draw, 19 are to 12 reference tables, such as a list of diagnosis codes, that have no uniqueness test. The codes are very likely unique. The fix is one test on each table, so the command line now shows such flags once, by cause: 343 joins come from 164 causes.
- **Four of the joins match on a range of dates**, and each of those models then numbers the matches so that a later step can keep one. The rule cannot see that.
