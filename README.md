# Lineage Cartographer

Reads a compiled dbt project and answers three questions about any column: where it comes from, what breaks if it changes, and whether it carries personal data into a mart.

It gets 120 of 120 held-out lineage questions right on a public healthcare dbt project of 309 models, and traces the whole project in about 1.3 seconds, from compiled SQL alone. On the same items, 41% of the links that sqlglot's own lineage function reports are not where the value comes from.

It did worse on SQL it had never met: 32 of 40 on a second project, where it said so for 6 of the 8 it got wrong. With those gaps fixed it gets 40 of 40 on fresh columns of that same project.

The Tuva answers it is scored against were drafted by Claude, which also wrote the tracer. A separate Claude agent, given only the SQL and the rules, labeled 50 items again and agreed on all 50. No person has checked them. The [results history](eval/results/history.md) says what has been measured and what that is worth.

Three risk rules run on top of it: personal data in a mart, a model without tests, and a join that may multiply rows. On 30 held-out planted issues they caught all 30, with one false alarm on 30 look-alikes. It cannot be used from the command line yet, and the explanations and demo are still to come.

- [Decision record](docs/decision-record.md): how columns are traced, and what was rejected
- [Threat model](docs/threat-model.md): mostly about wrong answers that look complete
- [Evaluation](docs/evaluation.md): segments, labeled sets and pass marks
- [Labeling rules](docs/labeling.md): how a correct answer is written down
- [Tuva Core](projects/tuva/README.md): the public dbt project it is developed and measured on
- [nba-monte-carlo](projects/nba/README.md): the second project, for testing whether the results carry over

## Run the checks

```
pip install -e ".[dev]"
python -m pytest
```

The code is under the [MIT License](LICENSE). Tuva Core's SQL, inside `projects/tuva`, stays under [Apache 2.0](projects/tuva/LICENSE), and nba-monte-carlo's, inside `projects/nba`, under its own [MIT License](projects/nba/LICENSE).
