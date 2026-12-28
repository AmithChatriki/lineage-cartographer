"""Turns a walk into a route that can be drawn: one stop for each table, joined by the SQL lines between them."""

from collections import defaultdict
from dataclasses import dataclass, field

from cartographer.edges import Kind
from cartographer.manifest import Manifest
from cartographer.project import TracedModel
from cartographer.walk import Step, Walk, ancestry, impact

STRENGTH = {Kind.ROW: 0, Kind.CONDITION: 1, Kind.VALUE: 2}


@dataclass
class Stop:
    node: str
    # The columns the route passes through here. None stands for the choice of rows.
    columns: dict[str | None, Kind] = field(default_factory=dict)


@dataclass
class Leg:
    start: str
    end: str
    kind: Kind
    # Lines of the SQL at the end of the leg, by how they use what comes in.
    lines: dict[Kind, set[int]] = field(default_factory=lambda: defaultdict(set))


@dataclass
class Route:
    stops: list[Stop]
    legs: list[Leg]
    unsure: dict[str, set[str]]


def route_back(id: str, column: str, traced: dict[str, TracedModel]) -> Route:
    """Every stop between a column and the places it starts."""
    return drawn(ancestry(id, column, traced), traced)


def route_on(id: str, column: str, manifest: Manifest, traced: dict[str, TracedModel]) -> Route:
    """Every stop that a change to this column can reach."""
    walk = impact(id, column, manifest, traced)
    return drawn(Walk([Step(id, column, Kind.VALUE), *walk.steps], walk.unsure), traced)


def drawn(walk: Walk, traced: dict[str, TracedModel]) -> Route:
    kinds = {(step.node, step.column and step.column.lower()): step.kind for step in walk.steps}
    stops: dict[str, Stop] = {}
    legs: dict[tuple[str, str], Leg] = {}
    for step in walk.steps:
        stops.setdefault(step.node, Stop(step.node)).columns[step.column] = step.kind
        if step.node not in traced:
            continue
        model = traced[step.node]
        trace = model.rows if step.column is None else model.column(step.column)
        for edge in trace.edges:
            reached = kinds.get((edge.upstream, edge.column.lower()))
            if reached is None:
                continue
            # A value read from a column that was itself only decided by the start carries no value of it.
            kind = Kind.CONDITION if edge.kind is Kind.VALUE and Kind.CONDITION in (step.kind, reached) else edge.kind
            leg = legs.setdefault((edge.upstream, step.node), Leg(edge.upstream, step.node, kind))
            leg.kind = max(leg.kind, kind, key=STRENGTH.get)
            leg.lines[kind].add(edge.line)
    return Route(list(stops.values()), list(legs.values()), walk.unsure)
