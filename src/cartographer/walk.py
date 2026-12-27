"""Follows links across the whole project: back to where a column starts, and on to what depends on it."""

from collections import defaultdict, deque
from dataclasses import dataclass

from cartographer.edges import Kind
from cartographer.manifest import Manifest
from cartographer.project import TracedModel

# A table's id and a column in lower case, or None for the rows of a model.
Place = tuple[str, str | None]


@dataclass(frozen=True)
class Step:
    """A column reached on the walk, and how it is tied to the column the walk began at."""

    node: str
    column: str | None
    # Value only when every link on the way passes the value on.
    kind: Kind


@dataclass
class Walk:
    steps: list[Step]
    # Models that were passed and have something untraced, with the reasons. The walk may be missing links there.
    unsure: dict[str, set[str]]


def ancestry(id: str, column: str, traced: dict[str, TracedModel]) -> Walk:
    """The column itself and every column behind it, back to the ones that no model made."""
    found: set[Step] = set()
    unsure: dict[str, set[str]] = defaultdict(set)
    waiting = deque([Step(id, column, Kind.VALUE)])
    while waiting:
        step = waiting.popleft()
        if step in found:
            continue
        found.add(step)
        if step.node not in traced:
            continue
        trace = traced[step.node].column(step.column)
        if trace.gaps:
            unsure[step.node] |= trace.gaps
        for edge in trace.edges:
            kind = Kind.VALUE if step.kind is edge.kind is Kind.VALUE else Kind.CONDITION
            waiting.append(Step(edge.upstream, edge.column, kind))
    return Walk(strongest(found), dict(unsure))


def origins(id: str, column: str, traced: dict[str, TracedModel]) -> Walk:
    """The columns that a column starts from: the ones that no model made."""
    walk = ancestry(id, column, traced)
    return Walk([step for step in walk.steps if step.node not in traced], walk.unsure)


def impact(id: str, column: str, manifest: Manifest, traced: dict[str, TracedModel]) -> Walk:
    """Everything downstream that a change to this column can reach.

    A model whose rows are chosen by the column is listed once, without following
    all of its columns: every one of them is affected in the same way.
    """
    users: dict[Place, set[tuple[str, str | None, Kind]]] = defaultdict(set)
    for model_id, model in traced.items():
        for name, trace in [*model.columns.items(), (None, model.rows)]:
            for edge in trace.edges:
                users[edge.upstream, edge.column.lower()].add((model_id, name, edge.kind))
    readers: dict[str, list[str]] = defaultdict(list)
    for model in manifest.models():
        for parent in model.depends_on:
            readers[parent].append(model.id)

    found: set[Step] = set()
    unsure: dict[str, set[str]] = defaultdict(set)
    waiting = deque([Step(id, column, Kind.VALUE)])
    while waiting:
        step = waiting.popleft()
        reached_from = set(users[step.node, step.column.lower()])
        for reader in readers[step.node]:
            unsure[reader] |= untraced(traced[reader])
            # A star over a table that declares nothing carries this column on without listing it.
            passed_on = traced[reader].column(step.column).edges if traced[reader].incomplete else ()
            if any((e.upstream, e.column.lower()) == (step.node, step.column.lower()) for e in passed_on):
                reached_from.add((reader, step.column, Kind.VALUE))
        for model_id, name, kind in reached_from:
            if name is None:
                found.add(Step(model_id, None, Kind.ROW))
                continue
            reached = Step(model_id, name, Kind.VALUE if step.kind is kind is Kind.VALUE else Kind.CONDITION)
            if reached not in found:
                found.add(reached)
                waiting.append(reached)
    return Walk(strongest(found), {id: reasons for id, reasons in unsure.items() if reasons})


def untraced(model: TracedModel) -> set[str]:
    reasons = {model.incomplete} if model.incomplete else set()
    return reasons.union(model.rows.gaps, *(trace.gaps for trace in model.columns.values()))


def strongest(steps: set[Step]) -> list[Step]:
    """Drops the condition link to a column that also has a value link."""
    kept = [step for step in steps
            if step.kind is not Kind.CONDITION or Step(step.node, step.column, Kind.VALUE) not in steps]
    return sorted(kept, key=lambda step: (step.node, step.column or "", step.kind))
