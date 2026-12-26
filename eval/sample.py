"""Draws the output columns and models that get labeled by hand.

The segment of a column is a guess from the shape of its SQL, made with
sqlglot's own lineage function, so that each segment can be filled. The guess
is not a label: whoever labels the column corrects it.

Usage: python eval/sample.py > eval/labels/tuva_sample.jsonl
"""

import csv
import gzip
import json
import random
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.lineage import lineage

PROJECT = Path(__file__).parents[1] / "projects" / "tuva"
SEED = 7
DEV, HELD_OUT = 10, 15
# In the order of docs/evaluation.md: a column that fits several goes to the last.
SEGMENTS = ("rename", "expression", "case", "aggregate", "window", "union", "star")
# Labeled independently by a second person, spread over the segments.
SECOND_LABELER = {
    "rename": 6, "expression": 6, "case": 7, "aggregate": 6,
    "window": 7, "union": 6, "star": 7, "row": 5,
}


def load_models() -> tuple[list[dict], dict]:
    manifest = json.loads(gzip.open(PROJECT / "manifest.json.gz").read())
    models = [node for node in manifest["nodes"].values() if node["resource_type"] == "model"]
    schema: dict = {"tuva": defaultdict(lambda: defaultdict(dict))}
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        for row in csv.DictReader(handle):
            schema["tuva"][row["schema"]][row["table"]][row["column"]] = row["type"]
    return models, json.loads(json.dumps(schema))


def starred_columns(tree: exp.Expression) -> dict[str, set[str]]:
    """For each named query that selects a star, the columns it also names itself."""
    named = {cte.alias: cte.this for cte in tree.find_all(exp.CTE)}
    named[""] = tree
    found = {}
    for name, query in named.items():
        for select in query.find_all(exp.Select):
            if select.is_star:
                found[name] = {item.alias_or_name for item in select.selects} - {"*"}
                break
    return found


def segment(column: str, sql: str, schema: dict) -> str:
    tree = sqlglot.parse_one(sql, dialect="duckdb")
    stars = starred_columns(tree)
    features = {"rename"}
    for node in lineage(column, sql, schema=schema, dialect="duckdb").walk():
        scope, _, name = node.name.rpartition(".")
        if scope in stars and (name or node.name) not in stars[scope]:
            features.add("star")
        if isinstance(node.source, exp.SetOperation) or isinstance(node.expression, exp.SetOperation):
            features.add("union")
        if not node.downstream:
            continue
        body = node.expression.unalias() if isinstance(node.expression, exp.Alias) else node.expression
        if isinstance(body, exp.Query):
            continue
        if body.find(exp.Window):
            features.add("window")
        elif body.find(exp.AggFunc):
            features.add("aggregate")
        if body.find(exp.Case):
            features.add("case")
        if not isinstance(body, exp.Column):
            features.add("expression")
    return max(features, key=SEGMENTS.index)


def classify(args: tuple[dict, dict]) -> list[tuple[str, str, str]]:
    model, schema = args
    columns = schema["tuva"].get(model["schema"], {}).get(model["alias"], {})
    found = []
    for column in columns:
        try:
            found.append((segment(column, model["compiled_code"], schema), model["unique_id"], column))
        except Exception as error:
            print(f"{model['name']}.{column}: {error}", file=sys.stderr)
            found.append(("unclassified", model["unique_id"], column))
    return found


def main() -> None:
    models, schema = load_models()
    with ProcessPoolExecutor() as pool:
        classified = [item for group in pool.map(classify, [(m, schema) for m in models], chunksize=4) for item in group]
    by_segment = defaultdict(list)
    for name, model, column in classified:
        by_segment[name].append((model, column))
    print({name: len(items) for name, items in by_segment.items()}, file=sys.stderr)

    generator = random.Random(SEED)
    number = 0
    for name in (*SEGMENTS, "row"):
        if name == "row":
            pool_ = sorted((m["unique_id"], None) for m in models if m["config"]["materialized"] != "ephemeral")
        else:
            pool_ = sorted(by_segment[name])
        for index, (model, column) in enumerate(generator.sample(pool_, DEV + HELD_OUT)):
            number += 1
            print(json.dumps({
                "id": f"T{number:03}", "segment": name, "split": "dev" if index < DEV else "held-out",
                "model": model, "column": column, "second_labeler": index % ((DEV + HELD_OUT) // SECOND_LABELER[name]) == 0
                and index // ((DEV + HELD_OUT) // SECOND_LABELER[name]) < SECOND_LABELER[name],
            }))


if __name__ == "__main__":
    main()
