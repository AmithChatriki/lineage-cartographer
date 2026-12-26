# Results history

One row per change to the tracer or the evaluation. Until the second labeler is done, every number is on the 80 dev items against Claude's drafted labels. Held-out items have not been scored.

| # | Date | Change | Value links: precision, recall | Condition links: precision, recall | Row links: precision, recall | Silent misses | Kept |
|---|---|---|---|---|---|---|---|
| 1 | 2026-12-26 | Baseline: sqlglot's lineage function, given the warehouse's real columns | 60% (85/142), 100% (85/85) | not told apart | not covered | not reported | As the baseline |
| 2 | 2026-12-26 | First tracer: its own walk over the parsed SQL, with three kinds of link and no warehouse | 100% (85/85), 100% (85/85) | 100% (79/79), 100% (79/79) | 100% (93/93), 100% (93/93) | 0 of 80 | Yes |

## How to read row 2

A perfect score on dev says less than it seems to. Claude wrote both the drafted labels and the tracer, so a rule misread once would be misread in both places and score as right. The 50 labels written by a second person exist to catch that, and they decide how far these numbers can be trusted.

Two checks do not depend on the labels, and run on every pull request. All 309 Tuva models come out with exactly the columns, in the order, that DuckDB built. And no link points at a column that does not exist.

Tuva also turned out to be plain SQL. It has no pivot, named window or `group by all`. The first version of the tracer got five such shapes wrong when tests were written for them, and Tuva alone would not have shown it.

## What row 1 shows

Given every table's columns, sqlglot misses no value link. What it cannot do is say how a column is used: on dev, 57 of the 142 links it reports are columns that only steer a value, such as a `partition by` or the test in a `case when`. All 36 it reports for window columns are of that sort.
