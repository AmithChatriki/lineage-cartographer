"""Walks one model's parsed SQL and traces each output column to the tables it reads.

The walk follows the query from the inside out: a named query or subquery is
traced first, and its columns then stand in for the names that refer to it.
"""

from dataclasses import dataclass, field, replace

from sqlglot import exp
from sqlglot.dialects.dialect import Dialect

from cartographer.edges import NOTHING, Edge, Form, Kind, Trace, gap, merge
from cartographer.uniqueness import FanOut, Name, SelectKeys, Uniqueness

INLINED_MODEL = "__dbt__cte__"

UNDECLARED = "a table whose columns are not declared"
MAYBE_MORE = "a table that may have more columns than it declares"
UNKNOWN_TABLE = "a table that is not in the manifest"
AMBIGUOUS = "a name that several tables could have"
UNKNOWN_NAME = "a name that no table in the query has"
DATA_DEPENDENT = "columns that depend on the data"

# What a function leaves of the value it is given. Anything not listed keeps it,
# so an unfamiliar function never hides personal data.
FORMS = {
    Form.HASHED: (exp.MD5, exp.MD5Digest, exp.SHA, exp.SHA2, exp.SHA1Digest, exp.SHA2Digest),
    Form.COUNTED: (exp.Count, exp.ApproxDistinct, exp.CountIf),
    Form.DERIVED: (
        exp.Add, exp.Sub, exp.Mul, exp.Div, exp.IntDiv, exp.Mod, exp.Sum, exp.Avg, exp.Length,
        exp.DateDiff, exp.TimestampDiff, exp.Extract, exp.Predicate, exp.Connector, exp.Not,
    ),
}
HASH_NAMES = ("md5", "sha", "hash")


@dataclass
class Table:
    """Something a query can select from: an upstream table, or the result of a query."""

    columns: dict[str, Trace] = field(default_factory=dict)
    # Columns are looked up by the name as the warehouse compares it. This is how it was written.
    written: dict[str, str] = field(default_factory=dict)
    # Set when this is an upstream table, whose columns are where tracing stops.
    node: str | None = None
    # Why there may be more columns than the ones listed.
    incomplete: str | None = None
    # The one table that any unlisted column must come from, and the line of the star that brings it.
    rest: "tuple[Table, int] | None" = None
    unique: Uniqueness = field(default_factory=Uniqueness)

    def add(self, name: str, written: str, trace: Trace) -> str:
        """Adds an output column, and returns its name. DuckDB numbers a repeated one: `id`, `id_1`."""
        number = 0
        unique = name
        while unique in self.columns:
            number += 1
            unique = f"{name}_{number}"
        self.columns[unique] = trace
        self.written[unique] = f"{written}_{number}" if number else written
        return unique

    def read(self, column: str, line: int) -> Trace:
        if self.node:
            return Trace(frozenset([Edge(self.node, self.written.get(column, column), Kind.VALUE, line)]))
        if column in self.columns:
            return self.columns[column]
        if self.rest:
            table, star_line = self.rest
            return table.read(column, star_line)
        return gap(self.incomplete or UNKNOWN_NAME)


@dataclass
class Scope:
    """The names that one `select` can use."""

    queries: dict[str, Table]
    outer: "Scope | None" = None
    tables: dict[str, Table] = field(default_factory=dict)
    aliases: dict[str, Trace] = field(default_factory=dict)
    joins: dict[str, exp.Join] = field(default_factory=dict)
    windows: dict[str, exp.Window] = field(default_factory=dict)
    # Columns named in `using`, which stand for the same column on both sides.
    shared: set[str] = field(default_factory=set)


class QueryTracer:
    def __init__(self, dialect: str, tables: dict[tuple[str, ...], Table], inlined: dict[str, Table]):
        self.dialect = Dialect.get_or_raise(dialect)
        self.tables = tables
        self.inlined = inlined
        self.rows: list[Trace] = []
        self.fan_outs: list[FanOut] = []

    def trace(self, tree: exp.Expression) -> tuple[Table, Trace]:
        """The model's output columns, and the columns that choose its rows."""
        result = self.query(tree, Scope({}))
        return result, merge(self.rows)

    def name(self, identifier: exp.Expression) -> str:
        """The name as the warehouse sees it, whatever case the SQL wrote it in."""
        if isinstance(identifier, exp.Identifier):
            return self.dialect.normalize_identifier(identifier.copy()).name
        return identifier.name

    # Queries

    def query(self, node: exp.Expression, scope: Scope) -> Table:
        scope = Scope(self.named_queries(node, scope), scope.outer)
        if isinstance(node, exp.Subquery):
            return self.query(node.this, scope)
        if isinstance(node, exp.SetOperation):
            return self.union(node, scope)
        if isinstance(node, exp.Select):
            return self.select(node, scope)
        return Table(incomplete=f"a {node.key} statement")

    def named_queries(self, node: exp.Expression, scope: Scope) -> dict[str, Table]:
        with_ = node.args.get("with_")
        if not with_:
            return scope.queries
        queries = dict(scope.queries)
        for cte in with_.expressions:
            name = cte.alias
            if name in self.inlined:
                queries[self.name(cte.args["alias"].this)] = self.inlined[name]
                continue
            inner = Scope(queries, scope.outer)
            if with_.args.get("recursive") and isinstance(cte.this, exp.SetOperation):
                # The first branch cannot refer to the query itself, so it gives the columns.
                queries = {**queries, self.name(cte.args["alias"].this): self.query(cte.this.this, inner)}
                inner = Scope(queries, scope.outer)
            result = self.query(cte.this, inner)
            queries = {**queries, self.name(cte.args["alias"].this): self.rename(result, cte)}
        return queries

    def rename(self, table: Table, node: exp.Expression) -> Table:
        """Applies the column names in `as t(a, b)`."""
        names = [self.name(column) for column in node.args["alias"].args.get("columns") or []] \
            if node.args.get("alias") else []
        if not names:
            return table
        columns = list(table.columns.values())
        written = {self.name(column): column.name for column in node.args["alias"].args["columns"]}
        return Table(dict(zip(names, columns)) | dict(list(table.columns.items())[len(names):]),
                     table.written | written, incomplete=table.incomplete)

    def union(self, node: exp.SetOperation, scope: Scope) -> Table:
        left, right = self.query(node.left, scope), self.query(node.right, scope)
        incomplete = left.incomplete or right.incomplete
        if node.args.get("by_name"):
            names = dict.fromkeys([*left.columns, *right.columns])
            pairs = {n: (left.columns.get(n, NOTHING), right.columns.get(n, NOTHING)) for n in names}
        elif incomplete:
            # Branches match by position, and the positions are not known.
            pairs = {name: (trace, gap(incomplete)) for name, trace in left.columns.items()}
        else:
            pairs = dict(zip(left.columns, zip(left.columns.values(), right.columns.values())))
        unique = Uniqueness({frozenset(pairs)} if node.args.get("distinct") else set())
        return Table({name: merge(pair) for name, pair in pairs.items()}, right.written | left.written,
                     incomplete=incomplete, unique=unique)

    def select(self, node: exp.Select, scope: Scope) -> Table:
        for item in [node.args.get("from_"), *node.args.get("joins", []), *node.args.get("laterals", [])]:
            if item:
                self.add_table(item, scope)
        for join in node.args.get("joins", []):
            self.choose_rows(join.args.get("on"), scope)
        scope.windows = {self.name(window.this): window for window in node.args.get("windows") or []}

        result = Table()
        sources: dict[str, Name | None] = {}
        expressions: dict[str, exp.Expression] = {}
        for position, item in enumerate(node.selects, 1):
            if item.is_star:
                for name, source in self.expand_star(item, scope, result).items():
                    sources[name] = source
                    expressions[name] = exp.column(name)
                continue
            if item.find(exp.Columns):
                result.incomplete, result.rest = DATA_DEPENDENT, None
                continue
            trace = self.value(item.unalias(), scope)
            name = self.name(item.args["alias"]) if item.args.get("alias") else (
                self.name(item.this) if isinstance(item, exp.Column) else item.output_name or f"_{position}"
            )
            source = self.owner(item.unalias(), scope)
            written = item.output_name or name
            if source and not item.args.get("alias"):
                written = scope.tables[source[0]].written.get(name, written)
            scope.aliases.setdefault(name, trace)
            name = result.add(name, written, trace)
            expressions[name] = item.unalias()
            sources[name] = source

        for clause in ("where", "having", "qualify"):
            self.choose_rows(node.args.get(clause), scope)
        if node.args.get("group"):
            self.group(node, list(result.columns.values()), scope)
        tables = {key: table.unique for key, table in scope.tables.items()}
        keys = SelectKeys(node, tables, scope.joins, lambda column: self.owner(column, scope))
        result.unique = keys.output(sources, expressions)
        if not keys.repeats_are_harmless():
            self.fan_outs.extend(replace(f, node=scope.tables[f.joined].node) for f in keys.fan_outs)
        return result

    def group(self, node: exp.Select, outputs: list[Trace], scope: Scope) -> None:
        group = node.args["group"]
        if group.args.get("all"):
            for item in node.selects:
                if not item.find(exp.AggFunc):
                    self.choose_rows(item.unalias(), scope)
        for key in group.iter_expressions():
            if isinstance(key, exp.Literal) and not key.is_string:
                self.rows.append(outputs[int(key.name) - 1].as_kind(Kind.ROW))
            else:
                self.choose_rows(key, scope)

    def add_table(self, item: exp.Expression, scope: Scope) -> None:
        body = item.this if isinstance(item, (exp.From, exp.Join)) else item
        table = self.table(body, scope)
        for identifier in item.args.get("using") or []:
            name = self.name(identifier)
            line = identifier.meta["line"]
            sides = [t for t in (*scope.tables.values(), table) if t.node or name in t.columns]
            self.rows.extend(side.read(name, line).as_kind(Kind.ROW) for side in sides)
            scope.shared.add(name)
        alias = body.args.get("alias")
        key = self.name(alias.this) if alias and alias.this else (
            self.name(body.this) if isinstance(body, exp.Table) else f"_{len(scope.tables)}"
        )
        scope.tables[key] = table
        if isinstance(item, exp.Join):
            scope.joins[key] = item

    def table(self, body: exp.Expression, scope: Scope) -> Table:
        if body.args.get("pivots"):
            return Table(incomplete=DATA_DEPENDENT)
        if isinstance(body, exp.Subquery):
            return self.rename(self.query(body, Scope(scope.queries, scope.outer)), body)
        if isinstance(body, exp.Lateral) and isinstance(body.this, exp.Subquery):
            return self.rename(self.query(body.this, Scope(scope.queries, scope)), body)
        if isinstance(body, exp.Values):
            names = [self.name(column) for column in body.args["alias"].args.get("columns") or []]
            return Table({name: NOTHING for name in names})
        if isinstance(body, exp.Unnest) and body.args.get("alias"):
            names = [self.name(column) for column in body.args["alias"].args.get("columns") or []]
            items = merge(self.value(item, scope) for item in body.expressions)
            return Table(dict.fromkeys(names, items), incomplete=None if names else DATA_DEPENDENT)
        if isinstance(body.this, exp.GenerateSeries):
            name = "range" if body.this.args.get("is_end_exclusive") else "generate_series"
            bounds = merge(self.value(bound, scope) for bound in body.this.iter_expressions())
            return self.rename(Table({name: bounds}, {name: name}), body)
        if isinstance(body, exp.Table) and isinstance(body.this, exp.Identifier):
            if not body.db and self.name(body.this) in scope.queries:
                return scope.queries[self.name(body.this)]
            key = tuple(part.name.lower() for part in body.parts)
            return self.tables.get(key) or Table(incomplete=UNKNOWN_TABLE)
        return Table(incomplete=f"a {body.key} in the from clause")

    def expand_star(self, item: exp.Expression, scope: Scope, result: Table) -> dict[str, Name | None]:
        """Adds the star's columns to the result, and says which column each one copies."""
        copies: dict[str, Name | None] = {}
        star = item if isinstance(item, exp.Star) else item.this
        line = star.meta["line"]
        only = self.name(item.args["table"]) if isinstance(item, exp.Column) else None
        excluded = {self.name(column.this if isinstance(column, exp.Column) else column)
                    for column in star.args.get("except_") or []}
        replaced = {self.name(alias.args["alias"]): alias.this for alias in star.args.get("replace") or []}
        renamed = {self.name(alias.this.this): alias.args["alias"] for alias in star.args.get("rename") or []}
        starred = [(key, table) for key, table in scope.tables.items() if not only or key == only]
        unlisted = [table for _, table in starred if table.incomplete]
        if len(unlisted) == 1 and not result.incomplete:
            result.rest = (unlisted[0], line)
        elif unlisted:
            result.rest = None
        for key, table in starred:
            for name in table.columns:
                if name in excluded or (name in scope.shared and name in result.columns):
                    continue
                trace = self.value(replaced[name], scope) if name in replaced else table.read(name, line)
                if name in renamed:
                    output = result.add(self.name(renamed[name]), renamed[name].name, trace)
                else:
                    output = result.add(name, table.written.get(name, name), trace)
                copies[output] = None if name in replaced else (key, name)
            result.incomplete = result.incomplete or table.incomplete
        return copies

    # Expressions

    def choose_rows(self, node: exp.Expression | None, scope: Scope) -> None:
        if node is not None:
            self.rows.append(self.value(node, scope).as_kind(Kind.ROW))

    def value(self, node: exp.Expression, scope: Scope) -> Trace:
        """Every column in an expression, told apart by whether its value can come out."""
        if isinstance(node, exp.Column):
            return self.column(node, scope)
        if isinstance(node, (exp.Star, exp.DataType)):
            return NOTHING
        if isinstance(node, exp.Exists):
            # Only whether a row exists comes out, and the filters inside are recorded as they are read.
            self.query(node.this, Scope(scope.queries, scope))
            return NOTHING
        if isinstance(node, exp.Query):
            result = self.query(node, Scope(scope.queries, scope))
            return merge(result.columns.values())
        if isinstance(node, exp.PositionalColumn):
            return gap("a column named by its position")
        if isinstance(node, exp.WithinGroup) and not node.this.find(exp.Column):
            # A percentile or a mode returns the column it orders by.
            return merge(self.value(ordered.this, scope) for ordered in node.expression.expressions)
        steering = [part for part in self.steering(node, scope) if part is not None]
        ids = {id(part) for part in steering}
        values = merge(self.value(part, scope) for part in node.iter_expressions() if id(part) not in ids)
        return merge([
            values.as_form(self.form(node)),
            *(self.value(part, scope).as_kind(Kind.CONDITION) for part in steering),
        ])

    @staticmethod
    def form(node: exp.Expression) -> Form:
        for form, types in FORMS.items():
            if isinstance(node, types):
                return form
        if isinstance(node, exp.Anonymous) and any(part in node.name.lower() for part in HASH_NAMES):
            return Form.HASHED
        return Form.KEPT

    def steering(self, node: exp.Expression, scope: Scope) -> list[exp.Expression | None]:
        """The parts of an expression that decide its value without being it."""
        if isinstance(node, (exp.Case, exp.If)):
            return [node.this]
        if isinstance(node, exp.Window):
            named = scope.windows.get(self.name(node.args["alias"])) if node.args.get("alias") else None
            return [*(node.args.get("partition_by") or []), node.args.get("order"),
                    *(self.steering(named, scope) if named else [])]
        if isinstance(node, exp.Filter):
            return [node.expression]
        if isinstance(node, exp.Order):
            return node.expressions
        return []

    def column(self, node: exp.Column, scope: Scope) -> Trace:
        parts = [(self.name(part), part.meta["line"]) for part in node.parts]
        owner: Scope | None = scope
        while owner:
            for (table, _), column in zip(parts, parts[1:]):
                if table in owner.tables:
                    return owner.tables[table].read(*column)
            owner = owner.outer
        # No table has the first name, so anything after it is a field of a struct.
        return self.unqualified(*parts[0], scope)

    def owner(self, node: exp.Expression, scope: Scope) -> Name | None:
        """The table in this `select` that a plain column belongs to."""
        if not isinstance(node, exp.Column) or isinstance(node.this, exp.Star):
            return None
        name = self.name(node.this)
        if node.args.get("table"):
            key = self.name(node.args["table"])
            return (key, name) if key in scope.tables else None
        having = [key for key, table in scope.tables.items() if name in table.columns] \
            or [key for key, table in scope.tables.items() if table.incomplete]
        return (having[0], name) if len(having) == 1 or name in scope.shared else None

    def unqualified(self, name: str, line: int, scope: Scope) -> Trace:
        having = [table for table in scope.tables.values() if name in table.columns]
        if len(having) == 1 or (having and name in scope.shared):
            return merge(table.read(name, line) for table in having)
        if having:
            return gap(AMBIGUOUS)
        # A table that declares nothing is the likelier owner of a name that no table lists. The
        # others may still have it, and then the answer is given but not called complete.
        undeclared = [table for table in scope.tables.values() if table.incomplete not in (None, MAYBE_MORE)]
        others = [table for table in scope.tables.values() if table.incomplete == MAYBE_MORE]
        alias = scope.aliases.get(name)
        if undeclared and alias and not any(edge.column == name for edge in alias.edges):
            # The alias is the likelier meaning, but a column of that name would win over it.
            return merge([alias, gap(AMBIGUOUS)])
        if len(undeclared) == 1:
            return merge([undeclared[0].read(name, line), gap(AMBIGUOUS) if others else NOTHING])
        if undeclared:
            return gap(AMBIGUOUS)
        if alias:
            return alias
        if len(others) == 1:
            return others[0].read(name, line)
        if others:
            return gap(AMBIGUOUS)
        if scope.outer:
            return self.unqualified(name, line, scope.outer)
        return gap(UNKNOWN_NAME)
