"""Traces every model in a project, upstream models first."""

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import SqlglotError

from cartographer.edges import NOTHING, Trace, gap, merge
from cartographer.manifest import Manifest, Node
from cartographer.query import INLINED_MODEL, MAYBE_MORE, UNDECLARED, UNKNOWN_NAME, QueryTracer, Table
from cartographer.uniqueness import FanOut, Uniqueness


@dataclass
class TracedModel:
    id: str
    columns: dict[str, Trace] = field(default_factory=dict)
    rows: Trace = NOTHING
    # Why there may be output columns that are not listed, and the one table they must come from.
    incomplete: str | None = None
    rest: tuple[Table, int] | None = None
    unique: Uniqueness = field(default_factory=Uniqueness)
    fan_outs: list[FanOut] = field(default_factory=list)

    def column(self, name: str) -> Trace:
        """The trace of a column by its name in any letter case, also when it is not listed."""
        for column, trace in self.columns.items():
            if column.lower() == name.lower():
                return trace
        if not self.incomplete:
            return gap(UNKNOWN_NAME)
        # Nothing shows that the column exists, so what is found is never called complete.
        found = self.rest[0].read(name, self.rest[1]) if self.rest else NOTHING
        return merge([found, gap(self.incomplete)])


def trace_project(manifest: Manifest) -> dict[str, TracedModel]:
    tables: dict[tuple[str, ...], Table] = {}
    inlined: dict[str, Table] = {}
    traced: dict[str, TracedModel] = {}

    def publish(node: Node, columns: list[str], incomplete: str | None, unique: Uniqueness) -> None:
        written = {compared(column, manifest.dialect): column for column in columns}
        tested = {frozenset(compared(column, manifest.dialect) for column in test.unique)
                  for test in manifest.tests if test.node == node.id and test.unique}
        unique = Uniqueness(unique.keys | tested, unique.firsts)
        table = Table(dict.fromkeys(written, NOTHING), written, node.id, incomplete, unique=unique)
        if node.ephemeral:
            inlined[INLINED_MODEL + node.name] = table
        elif node.relation:
            tables[relation_key(node.relation, manifest.dialect)] = table

    for node in manifest.nodes.values():
        if node.type != "model":
            columns = list(node.declared_columns)
            publish(node, columns, MAYBE_MORE if columns else UNDECLARED, Uniqueness())
    for node in manifest.models():
        model = trace_model(node, manifest.dialect, tables, inlined)
        traced[node.id] = model
        publish(node, list(model.columns), model.incomplete, model.unique)
    return traced


def trace_model(node: Node, dialect: str, tables: dict, inlined: dict) -> TracedModel:
    reason = None
    if node.language != "sql":
        reason = f"a {node.language} model"
    elif not node.sql:
        reason = "a model with no compiled SQL"
    else:
        try:
            tree = sqlglot.parse_one(node.sql, dialect=dialect)
        except SqlglotError:
            reason = "SQL that the parser rejects"
    if reason:
        return TracedModel(node.id, {c: gap(reason) for c in node.declared_columns}, gap(reason), reason)

    tracer = QueryTracer(dialect, tables, inlined)
    result, rows = tracer.trace(tree)
    columns = {result.written.get(name, name): trace for name, trace in result.columns.items()}
    return TracedModel(
        node.id, columns, rows, result.incomplete, result.rest, result.unique, tracer.fan_outs)


def compared(column: str, dialect: str) -> str:
    """A column name as the warehouse compares it, which in DuckDB ignores letter case."""
    return Dialect.get_or_raise(dialect).normalize_identifier(exp.to_identifier(column)).name


def relation_key(relation: str, dialect: str) -> tuple[str, ...]:
    return tuple(part.name.lower() for part in exp.to_table(relation, dialect=dialect).parts)
