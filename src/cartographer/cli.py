"""The command line: trace a column, see what depends on it, or list the risk flags."""

import argparse
import sys
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from cartographer.edges import Edge, Kind
from cartographer.flags import Flag, Rule, find_flags
from cartographer.manifest import Manifest, ManifestError, Node, load
from cartographer.project import TracedModel, trace_project
from cartographer.walk import Walk, impact, origins

KINDS = {
    Kind.VALUE: "the value comes from",
    Kind.CONDITION: "decided by",
    Kind.ROW: "rows chosen by",
}
REACHED = {
    Kind.VALUE: "holds the value",
    Kind.CONDITION: "is decided by it",
    Kind.ROW: "has its rows chosen by it",
}


class UsageError(Exception):
    """What was asked for is not in the project, with what to do about it."""


def find_table(manifest: Manifest, name: str) -> Node:
    found = [node for node in manifest.nodes.values() if name in (node.name, node.id)]
    if len(found) == 1:
        return found[0]
    if found:
        raise UsageError(f"Several tables are called {name}. Use one of: {', '.join(node.id for node in found)}")
    close = sorted(node.name for node in manifest.nodes.values() if name.lower() in node.name.lower())[:5]
    raise UsageError(f"No table is called {name}." + (f" Close: {', '.join(close)}" if close else ""))


def find_column(node: Node, asked: str, traced: dict[str, TracedModel]) -> str:
    """The column as the project writes it. One that may exist without being listed is taken as asked."""
    model = traced.get(node.id)
    names = model.columns if model else node.declared_columns
    for name in names:
        if name.lower() == asked.lower():
            return name
    if model and not model.incomplete:
        raise UsageError(f"{node.name} has no column {asked}. It has: {', '.join(names)}")
    return asked


def by_column(edges: Iterable[Edge], manifest: Manifest) -> list[str]:
    lines: dict[str, set[int]] = defaultdict(set)
    for edge in edges:
        lines[f"{manifest.nodes[edge.upstream].name}.{edge.column}"].add(edge.line)
    return [f"  {name}  (line{'s' if len(found) > 1 else ''} {', '.join(map(str, sorted(found)))})"
            for name, found in sorted(lines.items())]


def show_trace(node: Node, column: str, manifest: Manifest, traced: dict[str, TracedModel]) -> list[str]:
    if node.id not in traced:
        return [f"{node.name} is a {node.type}, so {column} starts here."]
    trace = traced[node.id].column(column)
    lines = [f"{node.name}.{column}: {trace.status}"]
    for kind, title in KINDS.items():
        edges = traced[node.id].rows.edges if kind is Kind.ROW else {e for e in trace.edges if e.kind is kind}
        if edges:
            lines.append(f"\n{title}")
            lines += by_column(edges, manifest)
    if not trace.edges and not trace.gaps:
        lines.append("\nIt comes from no column: a constant, a count of rows or a function such as random().")
    walk = origins(node.id, column, traced)
    starts = [step for step in walk.steps if step.kind is Kind.VALUE]
    if starts:
        lines.append("\nthe value starts in")
        lines += [f"  {manifest.nodes[step.node].name}.{step.column}" for step in starts]
    return lines + show_unsure(walk, manifest)


def show_impact(node: Node, column: str, manifest: Manifest, traced: dict[str, TracedModel]) -> list[str]:
    walk = impact(node.id, column, manifest, traced)
    models = {step.node for step in walk.steps}
    lines = [f"A change to {node.name}.{column} reaches {len(models)} model{'' if len(models) == 1 else 's'}."]
    for kind, title in REACHED.items():
        steps = [step for step in walk.steps if step.kind is kind]
        if steps:
            lines.append(f"\n{title}")
            lines += [f"  {manifest.nodes[s.node].name}" + (f".{s.column}" if s.column else "") for s in steps]
    return lines + show_unsure(walk, manifest)


def show_unsure(walk: Walk, manifest: Manifest) -> list[str]:
    if not walk.unsure:
        return []
    return ["\nnot fully traced, so links may be missing here"] + [
        f"  {manifest.nodes[id].name}: {'; '.join(sorted(reasons))}" for id, reasons in sorted(walk.unsure.items())
    ]


def show_flags(flags: list[Flag], manifest: Manifest) -> list[str]:
    lines = []
    for rule in Rule:
        causes: dict[str, list[Flag]] = defaultdict(list)
        for flag in flags:
            if flag.rule is rule:
                causes[flag.cause].append(flag)
        count = sum(map(len, causes.values()))
        shared = f", from {len(causes)} cause{'' if len(causes) == 1 else 's'}" if len(causes) < count else ""
        lines.append(f"{rule}: {count}{shared}")
        for cause, raised in sorted(causes.items(), key=lambda pair: (-len(pair[1]), pair[0])):
            names = sorted({manifest.nodes[flag.model].name for flag in raised})
            where = names[0] if len(names) == 1 else f"{len(raised)} times in {len(names)} models, such as {names[0]}"
            lines.append(f"  {raised[0].message}  ({where})")
        lines.append("")
    return lines[:-1]


def main() -> int:
    parser = argparse.ArgumentParser(prog="cartographer", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, what in [("trace", "where a column comes from"), ("impact", "what depends on a column")]:
        command = commands.add_parser(name, help=what)
        command.add_argument("manifest", type=Path, help="target/manifest.json, written by dbt compile")
        command.add_argument("table", help="a model, seed or source, by name")
        command.add_argument("column")
    command = commands.add_parser("flags", help="risks worth a look")
    command.add_argument("manifest", type=Path, help="target/manifest.json, written by dbt compile")
    command.add_argument("--mart", action="append", default=[], metavar="GLOB",
                         help="paths of the models people read directly, such as 'models/marts/*'")
    args = parser.parse_args()

    try:
        manifest = load(args.manifest)
        traced = trace_project(manifest)
        if args.command == "flags":
            lines = show_flags(find_flags(manifest, traced, tuple(args.mart)), manifest)
        else:
            node = find_table(manifest, args.table)
            show = show_trace if args.command == "trace" else show_impact
            lines = show(node, find_column(node, args.column, traced), manifest, traced)
    except (OSError, ManifestError, UsageError) as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
