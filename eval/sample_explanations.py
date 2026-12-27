"""Draws the 40 models and columns that Claude is asked to explain.

Only models with something to explain are drawn: 12 to 90 lines of SQL, and for
a column, more than one link. Models that share the last part of their name are
near copies in Tuva, so one of each is enough.

Usage: python eval/sample_explanations.py
"""

import json
import random
from pathlib import Path

from cartographer.manifest import load
from cartographer.project import trace_project

PROJECTS = Path(__file__).parents[1] / "projects"
SEED = 7
# How many models and how many columns to draw from each project.
DRAWN = {"tuva": 13, "nba": 7}


def main() -> None:
    chosen = random.Random(SEED)
    items = []
    for project, count in DRAWN.items():
        manifest = load(PROJECTS / project / "manifest.json.gz")
        traced = trace_project(manifest)
        kinds = {}
        for node in manifest.models():
            if node.language == "sql" and 12 <= len(node.sql.splitlines()) <= 90:
                kinds.setdefault(node.name.split("__")[-1], []).append(node.id)
        models = [chosen.choice(sorted(kinds[name])) for name in sorted(kinds)]
        chosen.shuffle(models)
        whole = [id for id in models if traced[id].rows.edges][:count]
        columns = []
        for id in models:
            telling = [name for name, trace in traced[id].columns.items() if len(trace.edges) > 1]
            if id not in whole and telling and len(columns) < count:
                columns.append((id, chosen.choice(telling)))
        items += [{"project": project, "model": id, "column": None} for id in whole]
        items += [{"project": project, "model": id, "column": column} for id, column in columns]
    chosen.shuffle(items)
    for number, item in enumerate(items, 1):
        print(json.dumps({"id": f"E{number:02}", "split": "dev" if number <= 20 else "held-out", **item}))


if __name__ == "__main__":
    main()
