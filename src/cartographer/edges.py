"""What the tracer knows about one column: where it comes from, and what it could not tell."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum


class Kind(StrEnum):
    VALUE = "value"
    CONDITION = "condition"
    ROW = "row"


@dataclass(frozen=True, order=True)
class Edge:
    upstream: str
    column: str
    kind: Kind
    line: int


class Status(StrEnum):
    RESOLVED = "resolved"
    PARTIAL = "partial"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class Trace:
    """The upstream columns behind an expression, and the reasons any may be missing."""

    edges: frozenset[Edge] = frozenset()
    gaps: frozenset[str] = frozenset()

    @property
    def status(self) -> Status:
        if not self.gaps:
            return Status.RESOLVED
        return Status.PARTIAL if self.edges else Status.UNRESOLVED

    def as_kind(self, kind: Kind) -> "Trace":
        """The same origins, used only to steer a value or to choose rows."""
        return Trace(frozenset(replace(edge, kind=kind) for edge in self.edges), self.gaps)


NOTHING = Trace()


def gap(reason: str) -> Trace:
    return Trace(gaps=frozenset([reason]))


def merge(traces: Iterable[Trace]) -> Trace:
    traces = list(traces)
    return Trace(
        frozenset().union(*(trace.edges for trace in traces)),
        frozenset().union(*(trace.gaps for trace in traces)),
    )
