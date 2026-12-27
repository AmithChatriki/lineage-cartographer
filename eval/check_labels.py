"""Checks a label file against the manifest: does every label point at something real?

An upstream model must be a direct dependency, the column must exist in the
warehouse, and the cited line must name the column or carry a star. This finds
slips in writing the labels down. It cannot tell whether a label is right.

Usage: python eval/check_labels.py eval/labels/tuva_labels.jsonl
"""

import csv
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parents[1]
PROJECT = ROOT / "projects" / "tuva"
SAMPLE = ROOT / "eval" / "labels" / "tuva_sample.jsonl"
STAR = re.compile(r"(?:^|[\s,.])\*\s*(?:,|$)")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def problems(label: dict, item: dict, nodes: dict, columns: dict) -> list[str]:
    model = nodes[item["model"]]
    sql = model["compiled_code"].splitlines()
    kinds = {"row"} if item["column"] is None else {"value", "condition"}
    found = []
    seen = set()
    for edge in label["edges"]:
        name = f"{edge['upstream']}.{edge['column']} ({edge['kind']})"
        key = (edge["upstream"], edge["column"], edge["kind"])
        if key in seen:
            found.append(f"{name}: written twice")
        seen.add(key)
        if edge["kind"] not in kinds:
            found.append(f"{name}: wrong kind for this item")
        if edge["upstream"] not in model["depends_on"]["nodes"]:
            found.append(f"{name}: not a direct dependency")
            continue
        upstream = nodes[edge["upstream"]]
        if edge["column"] not in columns[upstream["schema"], upstream["alias"]]:
            found.append(f"{name}: no such column")
        line = sql[edge["line"] - 1]
        if not (re.search(rf"\b{re.escape(edge['column'])}\b", line, re.I) or STAR.search(line)):
            found.append(f"{name}: line {edge['line']} does not mention it")
    return found


def main(path: Path) -> int:
    nodes = json.loads(gzip.open(PROJECT / "manifest.json.gz").read())["nodes"]
    columns = defaultdict(set)
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        for row in csv.DictReader(handle):
            columns[row["schema"], row["table"]].add(row["column"])
    items = {item["id"]: item for item in read_jsonl(SAMPLE)}

    labels = read_jsonl(path)
    count = 0
    for label in labels:
        for problem in problems(label, items[label["id"]], nodes, columns):
            count += 1
            print(f"{label['id']} {problem}")
    edges = sum(len(label["edges"]) for label in labels)
    print(f"{len(labels)} labels, {edges} edges, {count} problems")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
