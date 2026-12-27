# How the lineage labels are written

A label answers one question from the compiled SQL alone: which columns does this come from? Two readers who follow these rules on the same SQL should write the same label.

## What counts as upstream

- The columns of the seeds, sources and models that this model reads directly. Its own named queries (`with ... as`) are followed through, not listed.
- A query named `__dbt__cte__something` is another model that dbt pasted in. Stop there: that model's columns are the upstream columns.
- In a `union`, every branch counts. Columns match by position, not by name.
- A literal, a cast null and the run time have no upstream column. Neither does `count(*)`.

## Kinds, for a column

- **Value**: what the column holds can end up in the output, unchanged or transformed. This covers casts, arithmetic, every argument of a function such as `coalesce`, `nullif` or `concat`, what a `case` returns, and what `sum`, `max` or `count(x)` reads. A comparison that is itself the output, such as `a = b as is_same`, is a value of both sides.
- **Condition**: the column only decides which value comes out. This covers what `when` tests, what `case x when` compares, `partition by` and `order by` inside `over (...)`, and `filter (where ...)`.
- If a column is used both ways, it gets both.
- Along a chain of named queries, one condition step makes the whole path a condition. `case when rn = 1 then amount end`, where `rn` is `row_number() over (partition by person_id order by paid_date)`, has the value `amount` and the conditions `person_id` and `paid_date`.
- Joins, filters and grouping are left out here. They belong to the model's label.

## Rows, for a model

- Every upstream column used in `join ... on`, `using`, `where`, `having`, `qualify` or `group by`, anywhere in the model, including inside subqueries. The kind is always **row**.
- A filter on something computed counts for whatever it was computed from: `where rn = 1` brings in the columns of that window.
- `select distinct` and `union` without `all` are not counted.

## Lines

A drafted label also gives a line of the compiled SQL for each upstream column: where the query that reads that model names the column for this use, or the line of the star that carries it. `eval/check_labels.py` checks that the line does so. Lines are not part of the agreement figure.

## Who labels what

### Tuva

No person has checked these labels. Claude drafted all 200 Tuva labels, and a separate Claude agent then labeled 50 of them again, spread over the segments. It was given the SQL and these rules, without the drafts, the tracer or its results. Its session also showed some general notes about this project, which held no answers. A person was meant to label the 50, and the agent took that place.

The two readings agree on all 50 items and all 92 links, so there was nothing to settle. `python eval/agreement.py` repeats the comparison. It shows that the rules can be followed the same way twice. It does not show what a person would find: both readers are the same kind of model and can share a blind spot.

The fingerprint of the drafts, `eval/labels/tuva_labels.sha256`, was committed before the second reading, and the drafts only after it. Anyone can check that they were not changed in between:

```
cd eval/labels && sha256sum -c tuva_labels.sha256
```

Any later correction goes in as a separate commit, after the original drafts.

### nba-monte-carlo

Claude labeled these 80 columns alone, with no second reading. The tracer already existed by then. The first 40 (N01 to N40) were written from the SQL before it was run on this project. The second 40 were written before it was changed to do better on the first. `eval/labels/nba_labels.sha256` holds the fingerprint of both.
