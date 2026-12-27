# Results history

## Lineage

One row per change to the tracer or the evaluation. Until the second labeler is done, every number is on the 80 dev items against Claude's drafted labels. Held-out items have not been scored.

| # | Date | Change | Value links: precision, recall | Condition links: precision, recall | Row links: precision, recall | Silent misses | Kept |
|---|---|---|---|---|---|---|---|
| 1 | 2026-12-26 | Baseline: sqlglot's lineage function, given the warehouse's real columns | 60% (85/142), 100% (85/85) | not told apart | not covered | not reported | As the baseline |
| 2 | 2026-12-26 | First tracer: its own walk over the parsed SQL, with three kinds of link and no warehouse | 100% (85/85), 100% (85/85) | 100% (79/79), 100% (79/79) | 100% (93/93), 100% (93/93) | 0 of 80 | Yes |
| 3 | 2026-12-26 | A declared column list is no longer taken to be complete, after a flag case showed a star losing columns behind one | 100% (85/85), 100% (85/85) | 100% (79/79), 100% (79/79) | 100% (93/93), 100% (93/93) | 0 of 80 | Yes. Tuva's links do not change |

### How to read row 2

A perfect score on dev says less than it seems to. Claude wrote both the drafted labels and the tracer, so a rule misread once would be misread in both places and score as right. The 50 labels written by a second person exist to catch that, and they decide how far these numbers can be trusted.

Two checks do not depend on the labels, and run on every pull request. All 309 Tuva models come out with exactly the columns, in the order, that DuckDB built. And no link points at a column that does not exist.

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

Claude wrote the cases and the rules, so the cases may favour what the rules can do. The join cases are the exception: their labels are confirmed by running the SQL, 40 of 40. How often a flag raised on Tuva as published is worth raising is a separate question, and is not measured yet.
