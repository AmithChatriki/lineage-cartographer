"""Shows with made-up rows that each planted join multiplies rows, and that no look-alike does.

The labels of the fan-out cases are claims about SQL, so this runs the SQL. It
fills the tables a model reads with a few random rows that keep to the
project's uniqueness tests, and counts the model's rows before and after the
edit. A planted case has to grow in some draw. A look-alike must never grow.

Usage: python eval/fan_out_rows.py
"""

import csv
import gzip
import json
import random
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

from cartographer.flags import Rule
from cartographer.manifest import read
from flag_cases import CASES, Case, edited, named

PROJECT = Path(__file__).parents[1] / "projects" / "tuva"
PLANTED_DRAWS, LOOK_ALIKE_DRAWS, ROWS = 400, 60, 4


@cache
def published() -> dict:
    return json.loads(gzip.open(PROJECT / "manifest.json.gz").read())


@cache
def types() -> dict[tuple[str, str], dict[str, str]]:
    found = defaultdict(dict)
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        for row in csv.DictReader(handle):
            found[row["schema"], row["table"]][row["column"]] = row["type"]
    return found


def tables_read(sql: str) -> set[tuple[str, str]]:
    return {(t.db, t.name) for t in sqlglot.parse_one(sql, dialect="duckdb").find_all(exp.Table) if t.db}


def literals(*queries: str) -> dict[str, set[str]]:
    """The values each column is compared with, so that filters let some rows through."""
    found = defaultdict(set)
    for sql in queries:
        for equal in sqlglot.parse_one(sql, dialect="duckdb").find_all(exp.EQ):
            column, value = equal.this.find(exp.Column), equal.expression
            if column and isinstance(value, exp.Literal) and value.is_string:
                found[column.name].add(value.name)
    return found


def value(column: str, kind: str, known: dict[str, set[str]], rng: random.Random):
    if column == "year_month":
        # Compared with a month taken from a date, so it has to be the month the dates are in.
        return "202601"
    if kind.startswith(("DATE", "TIMESTAMP")):
        return f"2026-01-0{rng.randint(1, 4)}"
    if kind.startswith("VARCHAR"):
        return rng.choice(sorted(known[column]) * 3 + ["a", "b"] if known[column] else ["a", "b"])
    return rng.randint(1, 2)


def keep_unique(rows: list[dict], keys: list[frozenset[str]]) -> list[dict]:
    kept = []
    for row in rows:
        if not any(all(row[c] == other[c] for c in key) for other in kept for key in keys):
            kept.append(row)
    return kept


def count(sql: str, tables: dict[tuple[str, str], list[dict]]) -> int:
    with duckdb.connect() as db:
        db.execute("attach ':memory:' as tuva")
        for (schema, table), rows in tables.items():
            columns = types()[schema, table]
            db.execute(f'create schema if not exists tuva."{schema}"')
            db.execute(f'create table tuva."{schema}"."{table}" ({", ".join(f'"{c}" {t}' for c, t in columns.items())})')
            if rows:
                marks = ", ".join("?" * len(columns))
                db.executemany(f'insert into tuva."{schema}"."{table}" values ({marks})', [list(r.values()) for r in rows])
        return db.execute(f"select count(*) from ({sql.rstrip().rstrip(';')}\n)").fetchone()[0]


def unique_keys(raw: dict) -> dict[tuple[str, str], list[frozenset[str]]]:
    keys = defaultdict(list)
    for test in read(raw).tests:
        node = raw["nodes"].get(test.node)
        if node and test.unique:
            # Quoted names reach the test as a macro call, such as quote_column("plan").
            columns = {name.split('"')[1] if '"' in name else name.split("'")[1] if "'" in name else name for name in test.unique}
            keys[node["schema"], node["alias"]].append(frozenset(columns))
    return keys


def grows(case: Case) -> int | None:
    """The draw in which the edit adds rows, or None if it never does."""
    before, after = published(), edited(published(), case)
    model = case.model or next(e.model for e in case.edits if hasattr(e, "model"))
    old, new = named(before["nodes"], model)["compiled_code"], named(after["nodes"], model)["compiled_code"]
    known, keys_before, keys_after = literals(old, new), unique_keys(before), unique_keys(after)
    needed = sorted(tables_read(old) | tables_read(new))
    for draw in range(PLANTED_DRAWS if case.planted else LOOK_ALIKE_DRAWS):
        rng = random.Random(draw)
        drawn = {
            table: [{c: value(c, t, known, rng) for c, t in types()[table].items()} for _ in range(ROWS)]
            for table in needed
        }
        rows_before = {table: keep_unique(rows, keys_before[table]) for table, rows in drawn.items()}
        rows_after = {table: keep_unique(rows, keys_after[table]) for table, rows in drawn.items()}
        if count(new, rows_after) > count(old, rows_before):
            return draw
    return None


def main() -> int:
    cases = [case for case in CASES if case.rule is Rule.FAN_OUT]
    with ProcessPoolExecutor() as pool:
        draws = list(pool.map(grows, cases))
    wrong = 0
    for case, draw in zip(cases, draws):
        right = (draw is not None) == case.planted
        wrong += not right
        seen = "never grows" if draw is None else f"grows in draw {draw}"
        print(f"{case.id} {seen:20} {'' if right else 'NOT AS LABELED '}{case.what}")
    print(f"{len(cases) - wrong} of {len(cases)} cases behave as labeled")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
