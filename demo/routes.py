"""What the demo page is told about a project. The build and the visitor's browser both run this file."""

from collections import defaultdict

from cartographer.flags import Rule, find_flags
from cartographer.manifest import Manifest
from cartographer.project import TracedModel
from cartographer.route import route_back, route_on

FILES = {"seed": "file", "source": "source", "snapshot": "snapshot"}


def tables(manifest: Manifest, traced: dict[str, TracedModel]) -> list[dict]:
    """Every table with the columns that have an answer: those with something before them, and those with something after.

    A column that has neither would only give the visitor an empty map.
    """
    used = used_columns(manifest, traced)
    found = []
    for id, node in manifest.nodes.items():
        model = traced.get(id)
        columns = {name.lower(): name for name in (model.columns if model else node.declared_columns)}
        # A table that declares nothing is known only by the columns that others read from it.
        for name in used.get(id, {}).values():
            columns.setdefault(name.lower(), name)
        found.append({
            "id": id,
            "name": node.name,
            "all": len(columns),
            "back": [name for name in columns.values() if model and model.column(name).edges],
            "on": [name for key, name in columns.items() if key in used.get(id, {})],
        })
    return sorted(found, key=lambda table: (table["name"], table["id"]))


def used_columns(manifest: Manifest, traced: dict[str, TracedModel]) -> dict[str, dict[str, str]]:
    """The columns that any other table uses, by table and by name in lower case."""
    used: dict[str, dict[str, str]] = defaultdict(dict)
    for model in traced.values():
        for trace in [*model.columns.values(), model.rows]:
            for edge in trace.edges:
                used[edge.upstream].setdefault(edge.column.lower(), edge.column)
    # A star over a table that declares nothing carries columns on without listing them. What is read from
    # a table can come from the one before it, so the last tables go first.
    for model in reversed(manifest.models()):
        if traced[model.id].incomplete:
            for parent in filter(manifest.nodes.get, model.depends_on):
                known = traced[parent].columns if parent in traced else manifest.nodes[parent].declared_columns
                for name in [*known, *used[model.id].values()]:
                    if any((edge.upstream, edge.column.lower()) == (parent, name.lower())
                           for edge in traced[model.id].column(name).edges):
                        used[parent].setdefault(name.lower(), name)
    return used


def route(id: str, column: str, direction: str, manifest: Manifest, traced: dict[str, TracedModel]) -> dict:
    drawn = route_back(id, column, traced) if direction == "back" else route_on(id, column, manifest, traced)
    lines: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for leg in drawn.legs:
        for kind, found in leg.lines.items():
            lines[leg.end][str(kind)] |= found
    on_route = {stop.node for stop in drawn.stops}
    return {
        "asked": id,
        "column": column,
        "direction": direction,
        "stops": [{
            "id": stop.node,
            "name": manifest.nodes[stop.node].name,
            "what": what(manifest, stop.node),
            "columns": [[name, str(kind)] for name, kind in stop.columns.items()],
            "sql": manifest.nodes[stop.node].sql if stop.node in traced else None,
            "lines": {kind: sorted(found) for kind, found in lines[stop.node].items()},
            "gaps": sorted(drawn.unsure.get(stop.node, ())),
        } for stop in drawn.stops],
        "legs": [{"from": leg.start, "to": leg.end, "kind": str(leg.kind)}
                 for leg in sorted(drawn.legs, key=lambda leg: (leg.start, leg.end))],
        "elsewhere": sorted([manifest.nodes[id].name, sorted(reasons)]
                            for id, reasons in drawn.unsure.items() if id not in on_route),
    }


def what(manifest: Manifest, id: str) -> str:
    node = manifest.nodes[id]
    return FILES.get(node.type) or ("python" if node.language == "python" else "sql")


def flags(manifest: Manifest, traced: dict[str, TracedModel]) -> list[dict]:
    """The risk flags by rule, those with one cause counted together."""
    raised = find_flags(manifest, traced)
    shown = []
    for rule in Rule:
        causes = defaultdict(list)
        for flag in raised:
            if flag.rule is rule:
                causes[flag.cause].append(flag)
        ordered = sorted(causes.values(), key=len, reverse=True)
        shown.append({"rule": str(rule), "count": sum(map(len, ordered)), "causes": [
            {"message": found[0].message, "count": len(found), "table": manifest.nodes[found[0].model].name}
            for found in ordered
        ]})
    return shown
