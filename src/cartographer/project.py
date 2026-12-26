"""Traces every model in a project, upstream models first."""

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from cartographer.edges import NOTHING, Trace, gap
from cartographer.manifest import Manifest, Node
from cartographer.query import INLINED_MODEL, MAYBE_MORE, UNDECLARED, QueryTracer, Table
from cartographer.uniqueness import FanOut, Uniqueness


@dataclass
class TracedModel:
    id: str
    columns: dict[str, Trace] = field(default_factory=dict)
    rows: Trace = NOTHING
    # Why there may be output columns that are not listed.
    incomplete: str | None = None
    unique: Uniqueness = field(default_factory=Uniqueness)
    fan_outs: list[FanOut] = field(default_factory=list)


def trace_project(manifest: Manifest) -> dict[str, TracedModel]:
    tables: dict[tuple[str, ...], Table] = {}
    inlined: dict[str, Table] = {}
    traced: dict[str, TracedModel] = {}

    def publish(node: Node, columns: list[str], incomplete: str | None, unique: Uniqueness) -> None:
        tested = {test.unique for test in manifest.tests if test.node == node.id and test.unique}
        unique = Uniqueness(unique.keys | tested, unique.firsts)
        table = Table(dict.fromkeys(columns, NOTHING), node=node.id, incomplete=incomplete, unique=unique)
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
    return TracedModel(node.id, result.columns, rows, result.incomplete, result.unique, tracer.fan_outs)


def relation_key(relation: str, dialect: str) -> tuple[str, ...]:
    return tuple(part.name.lower() for part in exp.to_table(relation, dialect=dialect).parts)
