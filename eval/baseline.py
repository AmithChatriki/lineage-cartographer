"""Scores sqlglot's own lineage function on the same items, for comparison.

It gets help that the tracer does not: the real columns of every table, read
from the warehouse. It has one kind of link, so only value links are scored.

Usage: python eval/baseline.py LABELS [--held-out]
"""

import argparse
import csv
import gzip
import json
from pathlib import Path

import sqlglot
from lineage import SAMPLE, SEGMENTS, Score, percent, read_jsonl
from sqlglot import exp
from sqlglot.lineage import lineage

PROJECT = Path(__file__).parents[1] / "projects" / "tuva"
INLINED = "__dbt__cte__"


def tables(nodes: dict) -> tuple[dict, dict[str, str]]:
    """The schema sqlglot wants, and the model or seed behind each table name."""
    columns: dict = {}
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        for row in csv.DictReader(handle):
            columns.setdefault((row["schema"], row["table"]), {})[row["column"]] = row["type"]
    schema: dict = {"tuva": {}}
    owners = {}
    for node in nodes.values():
        found = columns.get((node["schema"], node["alias"]))
        if not found:
            continue
        inlined = node["config"].get("materialized") == "ephemeral"
        place = ("inlined", INLINED + node["name"]) if inlined else (node["schema"], node["alias"])
        schema["tuva"].setdefault(place[0], {})[place[1]] = found
        owners[".".join(place)] = node["unique_id"]
    return schema, owners


def stop_at_inlined_models(sql: str) -> exp.Expression:
    """Reads a pasted-in model as the table it stands for, as the labels do."""
    tree = sqlglot.parse_one(sql, dialect="duckdb")
    for cte in list(tree.find_all(exp.CTE)):
        if cte.alias.startswith(INLINED):
            with_ = cte.parent
            cte.pop()
            if not with_.expressions:
                with_.pop()
    for table in tree.find_all(exp.Table):
        if table.name.startswith(INLINED):
            table.set("db", exp.to_identifier("inlined"))
            table.set("catalog", exp.to_identifier("tuva"))
    return tree


def upstream(column: str, sql: str, schema: dict, owners: dict) -> set[tuple[str, str]]:
    found = set()
    for node in lineage(column, stop_at_inlined_models(sql), schema=schema, dialect="duckdb").walk():
        if isinstance(node.expression, exp.Table):
            table = node.expression
            found.add((owners[f"{table.db}.{table.name}"], node.name.rpartition(".")[2].strip('"')))
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--held-out", action="store_true")
    args = parser.parse_args()

    nodes = json.loads(gzip.open(PROJECT / "manifest.json.gz").read())["nodes"]
    nodes = {id: n for id, n in nodes.items() if n["resource_type"] in ("model", "seed")}
    schema, owners = tables(nodes)
    labels = {label["id"]: label["edges"] for label in read_jsonl(args.labels)}
    scores = {segment: Score() for segment in SEGMENTS if segment != "row"}
    for item in read_jsonl(SAMPLE):
        if item["column"] and (item["split"] == "held-out") == args.held_out:
            found = upstream(item["column"], nodes[item["model"]]["compiled_code"], schema, owners)
            labeled = {(e["upstream"], e["column"]) for e in labels[item["id"]] if e["kind"] == "value"}
            scores[item["segment"]].add(found, labeled)

    print("| Segment | Precision | Recall |\n|---|---|---|")
    for segment, score in scores.items():
        print(f"| {segment} | {percent(score.right, score.found)} | {percent(score.right, score.labeled)} |")


if __name__ == "__main__":
    main()
