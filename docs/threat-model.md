# Threat model: Lineage Cartographer

## Scope

The main threat is a wrong answer that looks complete: someone drops a column because the tool said nothing used it. The second is a project's SQL reaching a place its owner did not choose. Attacks on the operating system, on GitHub and on the warehouse are out of scope.

## Assets

| ID | Asset | Why it matters |
|---|---|---|
| A1 | The lineage graph and its "unresolved" marks | People delete and rename columns on its word |
| A2 | The manifest | All of a project's SQL, table names and descriptions, and sometimes a secret pasted into a config |
| A3 | The labeled edges and planted issues | If they are wrong, or tuned to the tool, every published number is wrong |
| A4 | The Anthropic API key | It spends money |
| A5 | The demo page | It runs in a visitor's browser |

## Trust boundaries

| ID | Boundary | What crosses it |
|---|---|---|
| TB1 | A dbt project to the tool | A manifest file, read as data. The tool does not run dbt, the project's macros or its SQL. |
| TB2 | The tool to the Anthropic API | One model's compiled SQL and its edges, only when the explain command is run. |
| TB3 | Claude's answer to the reader | Statements with line numbers. Each is checked before it is shown. |
| TB4 | A visitor's file to the demo page | A manifest opened in the tab. It never leaves it. |
| TB5 | Package sources to the build | sqlglot, dbt, Pyodide and Tuva, each pinned to a version or commit. |

## Threats and handling

| ID | Threat | Handling | What remains |
|---|---|---|---|
| T1 | A missing edge is reported as a complete answer | Each column carries a status and a reason. A column marked resolved with an edge missing is a silent miss, with its own pass mark | SQL shapes nobody labeled |
| T2 | The parser accepts SQL it does not understand. sqlglot passes `columns('a\|b')` through with no error and no columns traced | A list of constructs that always mark the column unresolved, with a test for each | A new dialect feature, until the list learns it |
| T3 | A personal data column has an unhelpful name | Project tags override names, and the output says detection is by tag and name | Untagged, oddly named columns |
| T4 | A comment or description in the SQL gives Claude instructions | Claude has no tools and cannot change the graph. Its text is shown as plain text, and a statement that names an upstream column the graph lacks is left out | A misleading but harmless sentence |
| T5 | Claude states something the cited lines do not support | Every statement is checked by rule and by a separate judging call, and left out if it fails. A second Claude reader measures what is still shown | Errors within the published rate, and errors that both readers would miss |
| T6 | The demo leaks a visitor's manifest | The page's content policy allows requests only to its own site, and the parser files are served from there too. The worker that runs the parser is started in a way that keeps that policy | A visitor's own browser extensions |
| T7 | A crafted manifest runs script in the page | Names and SQL are inserted as text, never as HTML. File size is capped | None known |
| T8 | A very large or hostile SQL file hangs the parser | There is no time limit yet. In the demo the parser runs beside the page, so the page stays usable | A run that has to be stopped by hand |
| T9 | The API key is committed or overspent | The key sits in a git-ignored `.env`. The explain command estimates cost first and stops at $1. No key in GitHub Actions | A key copied by hand elsewhere |
| T10 | Labels drift toward what the tool outputs | Labels are committed before the parser exists, later corrections are listed with a reason, and held-out results are not used for tuning | Blind spots shared by the two label readers, which are both Claude |

## What it can and cannot do

It can read a manifest, trace columns, list what a change affects, raise the three flags, and send one model's SQL to Claude when asked.

It cannot connect to a warehouse, run dbt or SQL, see any row of data, edit a project, or send anything from the demo page.
