# Lineage Cartographer

Reads a compiled dbt project and answers three questions about any column: where it comes from, what breaks if it changes, and whether it carries personal data into a mart.

It gets 120 of 120 held-out lineage questions right on a public healthcare dbt project of 309 models, and traces the whole project in about 1.3 seconds, from compiled SQL alone. On the same items, 41% of the links that sqlglot's own lineage function reports are not where the value comes from.

It did worse on SQL it had never met: 32 of 40 on a second project, where it said so for 6 of the 8 it got wrong. With those gaps fixed it gets 40 of 40 on fresh columns of that same project.

The Tuva answers it is scored against were drafted by Claude, which also wrote the tracer. A separate Claude agent, given only the SQL and the rules, labeled 50 items again and agreed on all 50. No person has checked them, or the explanations. The [results history](eval/results/history.md) says what has been measured and what that is worth.

Three risk rules run on top of it: personal data in a mart, a model without tests, and a join that may multiply rows. On 30 held-out planted issues they caught all 30, with one false alarm on 30 look-alikes. On the healthcare project as published, 49 of 50 flags drawn at random say something true.

Claude Haiku can put a column or a model into words, citing its SQL lines, and only what passes two checks is shown. On held-out items, a separate Claude agent agreed with 59 of 60 of the statements shown (98%). To get there, the checks leave out 10% of what Haiku writes, and 21 of 60 explanations lose a statement. What is left still holds 87% of the facts that a useful explanation must have.

- [Decision record](docs/decision-record.md): how columns are traced, and what was rejected
- [Threat model](docs/threat-model.md): mostly about wrong answers that look complete
- [Evaluation](docs/evaluation.md): segments, labeled sets and pass marks
- [Labeling rules](docs/labeling.md): how a correct answer is written down
- [Tuva Core](projects/tuva/README.md): the public dbt project it is developed and measured on
- [nba-monte-carlo](projects/nba/README.md): the second project, for testing whether the results carry over

## See it

**[Open the demo](https://amithchatriki.github.io/lineage-cartographer/)** in your browser. It draws three real routes as a train map, each stop with a plain name, a sentence and the SQL that matters. It answers questions such as "Where does a patient's birth date come from?", so it needs no knowledge of the projects. Below them the tool runs live in the browser, on either project or on a manifest of your own, which stays in the tab. A workflow rebuilds it whenever something it shows changes on main.

To build it yourself:

```
pip install -e .
cd demo && npm ci --ignore-scripts && cd ..
python demo/build.py
python -m http.server --directory demo/dist
```

Then open http://localhost:8000. The plain names are written by hand in [demo/stories.toml](demo/stories.toml). Everything else on the maps comes from the tracer, and a test checks that the browser finds the same routes. The explanation by Claude on the page is one from the held-out run, word for word, with the statement that the checks turned down.

## Use it

```
pip install -e .
dbt compile
cartographer trace target/manifest.json orders amount
cartographer impact target/manifest.json orders amount
cartographer flags target/manifest.json --mart 'models/marts/*'
```

`trace` shows where a column comes from, with the line that reads it. `impact` lists what a change to it reaches. Both say which models could not be fully traced. No warehouse is needed, and these three send nothing anywhere. For example, on the second project:

```
$ cartographer impact projects/nba/manifest.json.gz nba_raw_schedule series_id
A change to nba_raw_schedule.series_id reaches 7 models.

holds the value
  nba_post_season_schedule.series_id
  nba_schedules.series_id
  playoff_sim_r1.series_id
  playoff_sim_r2.series_id
  playoff_sim_r3.series_id
  playoff_sim_r4.series_id
  reg_season_simulator.series_id

has its rows chosen by it
  nba_post_season_schedule
  playoff_sim_r1
  playoff_sim_r2
  playoff_sim_r3
  playoff_sim_r4

not fully traced, so links may be missing here
  nba_results_log: a python model
  nba_tiebreakers_optimized: a python model
```

Claude Haiku 5.5 can put a model or a column into words:

```
pip install -e ".[explain]"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
cartographer explain target/manifest.json orders amount
```

This is what the held-out run says about one column of the second project:

```
nba_results_log.losing_team, explained by claude-haiku-5-5

- The `losing_team` column takes its value from the `home_team` or `visiting_team` column of `nba_elo_rollforward`, aliased `rl`.  (lines 20, 21, 28)

- `losing_team` is the `visiting_team` when `winning_team` equals `home_team`, and otherwise the `home_team`.  (lines 20, 21, 28)

- Rows come from `nba_elo_rollforward`, and each left join to other tables keeps every one of those rows.  (lines 28, 30, 31, 32, 33)

Cost: $0.0013
```

This is the only command that sends anything: the SQL of that one model and its links go to the Anthropic API. Each statement is checked by rule, for names that are not in its lines, and by a second call that sees only the statement and its lines. One that fails is left out, and the output says how many were. An explanation costs about $0.0016 and takes up to 15 seconds. The cost of every call is logged in `.cartographer-spend.jsonl` in the current folder, and a call that could take the total over $1 is not made.

## Run the checks

```
pip install -e ".[dev]"
python -m pytest
node --test 'demo/*.test.js'   # after building the demo
node --test demo/browser.check.js   # the same, with Chrome installed
```

The code is under the [MIT License](LICENSE). Tuva Core's SQL, inside `projects/tuva`, stays under [Apache 2.0](projects/tuva/LICENSE), and nba-monte-carlo's, inside `projects/nba`, under its own [MIT License](projects/nba/LICENSE). The built demo also carries Pyodide (MPL 2.0) and the Barlow and IBM Plex Mono fonts (SIL Open Font License).
