# Lineage Cartographer

Reads a compiled dbt project and answers three questions about any column: where it comes from, what breaks if it changes, and whether it carries personal data into a mart.

There is no parser yet, and so no result to report. The design, the pass marks and the test project are here first, and the labels come next, so that the parser is measured against answers it had no part in.

- [Decision record](docs/decision-record.md): how columns are traced, and what was rejected
- [Threat model](docs/threat-model.md): mostly about wrong answers that look complete
- [Evaluation](docs/evaluation.md): segments, labeled sets and pass marks
- [Tuva Core](projects/tuva/README.md): the public dbt project it is measured on

The code is under the [MIT License](LICENSE). Tuva Core's SQL, inside `projects/tuva`, stays under [Apache 2.0](projects/tuva/LICENSE).
