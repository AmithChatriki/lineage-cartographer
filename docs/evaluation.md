# Evaluation

Three labeled sets, one for each claim the project makes. Results are reported by segment. Pass marks apply to held-out items only and were set on 2026-12-26, before anything was measured.

## 1. Lineage accuracy: 255 output columns and 25 models

The unit is one output column of one model, labeled with every direct upstream column, the kind of edge and the line of compiled SQL that shows it. Columns are drawn at random within each segment, with a fixed seed.

| Segment | What it covers | Dev | Held-out |
|---|---|---|---|
| Rename | Passed through or renamed | 10 | 15 |
| Expression | Casts, `coalesce`, string and date functions | 10 | 15 |
| Case | `case when`, where value and condition edges must be told apart | 10 | 15 |
| Aggregate | `sum`, `count`, `max` with `group by` | 10 | 15 |
| Window | `over (partition by ... order by ...)` | 10 | 15 |
| Union | Columns matched by position across branches | 10 | 15 |
| Star | Reached through `select *` in at least one step | 10 | 15 |
| Row edges | Joins, filters and grouping, labeled per model | 10 | 15 |
| Transfer | nba-monte-carlo, all shapes mixed. Scored before any tuning on it, then used as dev | 0 | 40 |
| Second transfer | Fresh columns of nba-monte-carlo, drawn before the tracer was changed | 0 | 40 |

A column that fits several segments goes to the one lowest in the table.

Labels are written from the compiled SQL by the rules in [labeling.md](labeling.md): Tuva's before the parser existed, and the transfer set's before the parser was run on that project. A fingerprint of the drafts is taken first. Claude drafts them, and a separate Claude agent labels 50 of the Tuva items again from the SQL and the rules alone. The agreement between the two is reported, and every disagreement is settled by reading the SQL. The plan was for a person to do the second reading. That changed on 2026-12-27, before any held-out lineage item was scored.

| Metric | Pass mark on held-out |
|---|---|
| Value edges: precision and recall | At least 95% in every Tuva segment |
| Condition and row edges: precision and recall | At least 90% |
| Transfer set: precision and recall over all edges | At least 90% |
| Silent misses: columns marked resolved with an edge missing | At most 2 of 145 held-out columns |
| Unresolved columns | Reported by reason. Their missing edges count against recall |

With 15 held-out columns in a segment, one wrong column moves the result by several points, so counts are printed beside every percentage.

Baselines, on value edges only: sqlglot's own lineage function, and dbt v2's column lineage if its strict analysis accepts Tuva.

## 2. Risk flags: 60 planted issues and 60 look-alikes

Each planted issue is a small edit to a copy of Tuva, listed in `eval/flag_cases.py` with the model where a flag should appear. Each look-alike is a similar edit that should raise nothing. Half of each are dev and half held-out.

| Flag | Planted (20 each) | Look-alikes (20 each) |
|---|---|---|
| Personal data in a mart | Email or name added directly, renamed, joined into another string, carried by a star, or hashed | `count(distinct email)`, `address_type`, a personal column that stops at staging |
| Model without tests | All tests removed from a model; a mart left with only `not_null` | A mart whose uniqueness test covers several columns |
| Fan-out join | Uniqueness test removed, `group by` dropped from the joined side, part of a composite key left out, a date-range join | Joined side made unique by `distinct`, `group by` or `row_number() = 1` |

The labels of the join cases are checked by running them. `eval/fan_out_rows.py` fills the tables each model reads with a few random rows on DuckDB and counts the model's rows before and after the edit: every planted one grows in some draw, and no look-alike grows in 60.

| Metric | Pass mark on held-out |
|---|---|
| Recall per flag | At least 9 of 10 |
| False alarms per flag, on look-alikes | At most 1 of 10 |
| Precision on Tuva as published | 50 flags drawn at random and read one by one against the SQL, by Claude. Reported, with no pass mark |

## 3. Explanation grounding: 40 explanations

Twenty dev and 20 held-out models or columns. Each held-out one is run three times. Claude Haiku 5.5 writes them, and total model spend stops at $1.

A claim is shown to the user only if it passes both of these checks:

1. **By rule.** It cites at least one line that exists. Every column or table it names appears in its lines or in the resolved edges. No upstream column is named that the graph lacks.
2. **By a judge.** Haiku 5.5, in a separate call that sees only the claim and its lines, says the lines support it.

The lines are the ones Claude cites, plus the ones that say which table a short name stands for and any gap of up to three lines. Those are looked up from the parsed query.

What is measured on the held-out items:

- **Shown claims.** A separate Claude agent, a larger model, reads 60 shown claims with their lines. Another 30, dropped or broken, are mixed in, and it is not told which are which. No person reads them, and the README says so.
- **The judge.** How often it agrees with that agent over the 90.
- **Can the checks fail?** Thirty claims are broken on purpose.
- **Coverage.** Each item has two or three facts that a useful explanation must include, written down with their lines before the first run. A fact counts as present when a shown claim cites one of its lines.

The first mark covers only what is shown, and leaving claims out is part of how it is met. So the share of claims left out, and how many explanations lose one or more, are reported next to it wherever it appears.

| Metric | Pass mark on held-out |
|---|---|
| Shown claims that the agent supports | At least 95% (57 of 60) |
| Shown claims naming an upstream column the graph lacks | 0 |
| Required facts present in what is shown | At least 80% |
| Broken claims caught | At least 27 of 30 |
| Agreement of the judge and the agent | At least 90% (81 of 90) |
| Claims left out, and explanations that lose one or more | Reported, no mark |

The held-out run is made once, right after a development run with the same instructions in which at least 85% of claims are shown, 80% of facts are present and 27 broken claims are caught.

This section changed on 2026-12-27, after three development runs and before any held-out one. At first every claim was shown, and the judge's own count of supported claims was the score. The development runs showed that the judge turned down many claims that a second reader accepts, and that Haiku writes about one unsupported claim in seven. So claims are now dropped when a check fails, and the score comes from the reader, because a judge cannot grade its own filter. The marks for support, invented columns, coverage and broken claims are the ones set at the start.

## Speed and cost

| Measure | Target |
|---|---|
| Full graph for Tuva, p95 of 20 runs on a GitHub runner | Under 60 s |
| Trace or impact for one column, p95 | Under 100 ms |
| One explanation, p95 | Under 15 s |
| Cost per explanation that passes every check | Reported |

The speed targets are guesses until the first run. If one changes, the results history says when and why.
