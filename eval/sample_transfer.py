"""Draws 40 output columns of nba-monte-carlo, the project that nothing is tuned on.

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


def main() -> None:
    nodes = json.loads(gzip.open(PROJECT / "manifest.json.gz").read())["nodes"].values()
    models = {(n["schema"], n["alias"]): n["unique_id"] for n in nodes
              if n["resource_type"] == "model" and n["language"] == "sql"}
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        columns = [(models[key], row["column"]) for row in csv.DictReader(handle)
                   if (key := (row["schema"], row["table"])) in models]
    drawn = random.Random(SEED).sample(sorted(columns), COUNT)
    for number, (model, column) in enumerate(sorted(drawn), 1):
        print(json.dumps({"id": f"N{number:02}", "segment": "transfer", "split": "held-out",
                          "model": model, "column": column}))


if __name__ == "__main__":
    main()
