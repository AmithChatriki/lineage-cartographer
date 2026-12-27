"""Scores the traced lineage against the labels, one segment at a time.

Usage: python eval/lineage.py tuva|nba [--held-out] [--misses]

Only the dev items are scored unless --held-out is given, so that work on the
tracer is not steered by the held-out ones. --misses prints what went wrong,
and is refused for held-out items.
"""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from cartographer.edges import Kind, Status, Trace
from cartographer.manifest import load
from cartographer.project import TracedModel, trace_project

ROOT = Path(__file__).parents[1]
LABELS = ROOT / "eval" / "labels"
SEGMENTS = ("rename", "expression", "case", "aggregate", "window", "union", "star", "row", "transfer")
# Upstream table, upstream column and kind. The line is checked apart from this.
Link = tuple[str, str, str]


@dataclass
class Score:
    """Links found, links labeled, and links that are both."""

    right: int = 0
    found: int = 0
    labeled: int = 0

    def add(self, found: set[Link], labeled: set[Link]) -> None:
        self.right += len(found & labeled)
        self.found += len(found)
        self.labeled += len(labeled)


@dataclass
class Result:
    by_segment: dict[str, dict[str, Score]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(Score)))
    exact: Counter = field(default_factory=Counter)
    items: Counter = field(default_factory=Counter)
    silent: list[str] = field(default_factory=list)
    gaps: Counter = field(default_factory=Counter)
    misses: list[str] = field(default_factory=list)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def read_set(project: str, split: str) -> tuple[list[dict], dict[str, list[dict]]]:
    """The items of one split, and the labeled links of every item by its id."""
    items = [item for item in read_jsonl(LABELS / f"{project}_sample.jsonl") if item["split"] == split]
    labels = {label["id"]: label["edges"] for label in read_jsonl(LABELS / f"{project}_labels.jsonl")}
    return items, labels


def traced(item: dict, models: dict[str, TracedModel]) -> Trace:
    model = models[item["model"]]
    return model.rows if item["column"] is None else model.column(item["column"])


def score(items: list[dict], labels: dict[str, list[dict]], models: dict[str, TracedModel]) -> Result:
    result = Result()
    for item in items:
        trace = traced(item, models)
        # DuckDB ignores letter case in names, so `vistm` and `VisTm` are one column.
        found = {(e.upstream, e.column.lower(), str(e.kind)) for e in trace.edges}
        labeled = {(e["upstream"], e["column"].lower(), e["kind"]) for e in labels[item["id"]]}
        for kind in Kind:
            result.by_segment[item["segment"]][kind].add(
                {link for link in found if link[2] == kind}, {link for link in labeled if link[2] == kind})
        result.items[item["segment"]] += 1
        result.exact[item["segment"]] += found == labeled
        result.gaps.update(trace.gaps)
        if labeled - found and trace.status is Status.RESOLVED:
            result.silent.append(item["id"])
        name = f"{item['id']} {item['model'].split('.')[-1]}.{item['column'] or '(rows)'}"
        result.misses += [f"{name}: missing {link}" for link in sorted(labeled - found)]
        result.misses += [f"{name}: extra {link}" for link in sorted(found - labeled)]
    return result


def percent(right: int, total: int) -> str:
    return f"{100 * right / total:.0f}% ({right}/{total})" if total else "none"


def table(result: Result) -> str:
    lines = ["| Segment | Exact | Kind | Precision | Recall |", "|---|---|---|---|---|"]
    for segment in SEGMENTS:
        shown = {kind: s for kind, s in result.by_segment[segment].items() if s.found or s.labeled}
        for position, (kind, s) in enumerate(shown.items()):
            exact = f"{result.exact[segment]} of {result.items[segment]}" if position == 0 else ""
            lines.append(f"| {segment if position == 0 else ''} | {exact} | {kind} "
                         f"| {percent(s.right, s.found)} | {percent(s.right, s.labeled)} |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("project", choices=["tuva", "nba"])
    parser.add_argument("--held-out", action="store_true")
    parser.add_argument("--misses", action="store_true")
    args = parser.parse_args()
    if args.held_out and args.misses:
        parser.error("held-out misses are not shown, so that nobody tunes on them")

    items, labels = read_set(args.project, "held-out" if args.held_out else "dev")
    manifest = load(ROOT / "projects" / args.project / "manifest.json.gz")
    result = score(items, labels, trace_project(manifest))

    columns = sum(item["column"] is not None for item in items)
    print(table(result))
    print(f"\nSilent misses: {len(result.silent)} of {len(items)} items ({columns} columns)")
    print(f"Unresolved, by reason: {dict(result.gaps) or 'none'}")
    if args.misses:
        print("\n" + "\n".join(result.misses))


if __name__ == "__main__":
    main()
