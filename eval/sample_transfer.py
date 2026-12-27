"""Draws two sets of 40 output columns from nba-monte-carlo.

The first set was scored before anything was tuned on the project, and then
used to improve the tracer. The second was drawn to score the improved tracer.

Any column of any SQL model can be drawn. The four Python models are left out,
because they have no SQL to read a label from.

Usage: python eval/sample_transfer.py > eval/labels/nba_sample.jsonl
"""

import csv
import gzip
import json
import random
from pathlib import Path

PROJECT = Path(__file__).parents[1] / "projects" / "nba"
SEED, COUNT = 7, 40
SPLITS = ("dev", "held-out")


def main() -> None:
    nodes = json.loads(gzip.open(PROJECT / "manifest.json.gz").read())["nodes"].values()
    models = {(n["schema"], n["alias"]): n["unique_id"] for n in nodes
              if n["resource_type"] == "model" and n["language"] == "sql"}
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        columns = [(models[key], row["column"]) for row in csv.DictReader(handle)
                   if (key := (row["schema"], row["table"])) in models]
    drawn = random.Random(SEED).sample(sorted(columns), COUNT)
    rest = sorted(set(columns) - set(drawn))
    drawn = sorted(drawn) + sorted(random.Random(SEED).sample(rest, COUNT))
    for position, (model, column) in enumerate(drawn):
        print(json.dumps({"id": f"N{position + 1:02}", "segment": "transfer", "split": SPLITS[position // COUNT],
                          "model": model, "column": column}))


if __name__ == "__main__":
    main()
