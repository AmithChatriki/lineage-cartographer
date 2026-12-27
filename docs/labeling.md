# How the lineage labels are written

A label answers one question from the compiled SQL alone: which columns does this come from? Two people who follow these rules on the same SQL should write the same label.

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

Claude drafts all 200 Tuva labels. Amit Chatriki labels 50 of them, spread over the segments, from the same SQL and these rules. Many models in the project are near copies of each other, so one drafted label can give away another. The drafts therefore stay out of the repository until his are finished. What is committed first is their fingerprint, `eval/labels/tuva_labels.sha256`, so anyone can check later that the drafts were not changed after his answers came in:

```
cd eval/labels && sha256sum -c tuva_labels.sha256
```

Corrections made while settling disagreements go in as a separate commit, after the original drafts.
