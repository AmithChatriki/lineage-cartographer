# Lineage Cartographer

Reads a compiled dbt project and answers three questions about any column: where it comes from, what breaks if it changes, and whether it carries personal data into a mart.

The first tracer works: it traces all 309 models of a public healthcare dbt project in about 1.3 seconds, from compiled SQL alone. There is no headline accuracy yet. It agrees with every drafted label on the 80 development items, but the same author wrote both, so the figure that counts waits for a second person's labels. The [results history](eval/results/history.md) says what has been measured and what that is worth.

Three risk rules run on top of it: personal data in a mart, a model without tests, and a join that may multiply rows. On 30 held-out planted issues they caught all 30, with one false alarm on 30 look-alikes. It cannot be used from the command line yet, and the explanations and demo are still to come.

- [Decision record](docs/decision-record.md): how columns are traced, and what was rejected
- [Threat model](docs/threat-model.md): mostly about wrong answers that look complete
- [Evaluation](docs/evaluation.md): segments, labeled sets and pass marks
- [Labeling rules](docs/labeling.md): how a correct answer is written down
- [Tuva Core](projects/tuva/README.md): the public dbt project it is measured on

## Run the checks

```
pip install -e ".[dev]"
python -m pytest
```

The code is under the [MIT License](LICENSE). Tuva Core's SQL, inside `projects/tuva`, stays under [Apache 2.0](projects/tuva/LICENSE).
