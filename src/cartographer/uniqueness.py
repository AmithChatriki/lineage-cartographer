"""Works out which columns identify a row, to tell whether a join can multiply rows.

A key is a set of columns that no two rows share. Keys start from the project's
uniqueness tests and from `group by`, `distinct` and first-row filters, and
pass through a query as long as no join can multiply its rows. The empty key
means that there is one row at most.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from sqlglot import exp

# A column of one table in a `select`: the table's alias there, and the column.
Name = tuple[str, str]
Key = frozenset

# With a repeated row these return the same answer.
SAFE_TO_REPEAT = (exp.Max, exp.Min, exp.AnyValue, exp.LogicalOr, exp.LogicalAnd)
# Enough to find a key if there is one, without growing with every join.
MOST_KEYS = 24


@dataclass
class Uniqueness:
    """The keys of a table, and its columns that number rows within a partition."""

    keys: set[Key] = field(default_factory=set)
    firsts: dict[str, Key] = field(default_factory=dict)


@dataclass(frozen=True)
class FanOut:
    """A join whose joined side was not shown to have one row per match."""

    line: int
    joined: str
    columns: tuple[str, ...]
    # The upstream table, when the join is to one directly.
    node: str | None = None


def conjuncts(condition: exp.Expression | None) -> Iterable[exp.Expression]:
    if condition is None:
        return []
    if isinstance(condition, (exp.Where, exp.Qualify, exp.Paren)):
        return conjuncts(condition.this)
    return condition.flatten() if isinstance(condition, exp.And) else [condition]


def bare(node: exp.Expression) -> exp.Expression:
    while isinstance(node, (exp.Paren, exp.Cast)):
        node = node.this
    return node


class SelectKeys:
    """Follows the keys of one `select` through its joins and into its output."""

    def __init__(self, node: exp.Select, tables: dict[str, Uniqueness], joins: dict[str, exp.Join],
                 owner: Callable[[exp.Column], Name | None]):
        self.node = node
        self.tables = tables
        self.joins = joins
        self.owner = owner
        self.filters = [*conjuncts(node.args.get("where")), *conjuncts(node.args.get("qualify"))]
        self.fan_outs: list[FanOut] = []

    def equal(self, conditions: Iterable[exp.Expression]) -> list[tuple[Name, exp.Expression]]:
        """Each column that a condition fixes, with what it is equal to."""
        found = []
        for condition in conditions:
            if isinstance(condition, (exp.EQ, exp.NullSafeEQ)):
                for one, other in ((condition.this, condition.expression), (condition.expression, condition.this)):
                    if isinstance(bare(one), exp.Column) and (name := self.owner(bare(one))):
                        found.append((name, other))
        return found

    def reads(self, node: exp.Expression) -> set[str]:
        return {name[0] for column in node.find_all(exp.Column) if (name := self.owner(column))}

    def fixed(self, table: str, conditions: Iterable[exp.Expression]) -> tuple[set[str], set[str]]:
        """The columns of a table fixed by the other tables, and those equal to 1."""
        columns, ones = set(), set()
        for (owner, column), other in self.equal(conditions):
            if owner == table and table not in self.reads(other):
                columns.add(column)
                if other == exp.Literal.number(1):
                    ones.add(column)
        return columns, ones

    def follow(self) -> set[frozenset[Name]]:
        """The keys of the joined rows, recording every join that may multiply them."""
        order = list(self.tables)
        if not order:
            return {frozenset()}
        first = order[0]
        constants = [c for c in self.filters if len(self.reads(c)) == 1]
        keys = self.own_keys(first, constants)
        for alias in order[1:]:
            join = self.joins.get(alias)
            own = self.own_keys(alias, constants)
            if join is None:
                # Lateral views are read once for each row and are not judged.
                keys = set()
                continue
            if join.args.get("kind") in ("SEMI", "ANTI") or join.side in ("SEMI", "ANTI"):
                continue
            conditions = [*conjuncts(join.args.get("on")), *([] if join.args.get("on") else self.filters)]
            fixed, ones = self.fixed(alias, [*conditions, *constants])
            fixed |= {identifier.name for identifier in join.args.get("using") or []}
            first_rows = {self.tables[alias].firsts[c] for c in ones if c in self.tables[alias].firsts}
            if any(key <= fixed for key in self.tables[alias].keys | first_rows):
                continue
            if fixed or join.args.get("on"):
                self.fan_outs.append(FanOut(self.line(join), alias, tuple(sorted(fixed))))
            keys = {a | b for a in keys for b in own}
            keys = set(sorted(keys, key=lambda key: (len(key), sorted(key)))[:MOST_KEYS])
        return keys

    def own_keys(self, alias: str, constants: list[exp.Expression]) -> set[frozenset[Name]]:
        fixed, ones = self.fixed(alias, constants)
        table = self.tables[alias]
        keys = table.keys | {table.firsts[column] for column in ones if column in table.firsts}
        return {frozenset((alias, column) for column in key - fixed) for key in keys}

    @staticmethod
    def line(join: exp.Join) -> int:
        named = join.this.find(exp.Identifier)
        return named.meta.get("line", 1) if named else 1

    def output(self, sources: dict[str, Name | None], expressions: dict[str, exp.Expression]) -> Uniqueness:
        """The keys of the result. `sources` gives the column that each output is a copy of."""
        keys = self.follow()
        names: dict[Name, str] = {}
        for output, source in sources.items():
            if source:
                names.setdefault(source, output)
        # An inner join on equality makes either side's column stand for the other's.
        for join in self.joins.values():
            if not join.side:
                for one, other in self.equal(conjuncts(join.args.get("on"))):
                    if isinstance(bare(other), exp.Column) and (twin := self.owner(bare(other))) in names:
                        names.setdefault(one, names[twin])

        def named(key: Iterable[Name | None]) -> frozenset[str] | None:
            columns = [names.get(name) for name in key]
            return None if None in columns else frozenset(columns)

        partitions = {
            output: named(self.owner(bare(part)) if isinstance(bare(part), exp.Column) else None
                          for part in item.args.get("partition_by") or [])
            for output, item in expressions.items()
            if isinstance(item, exp.Window) and isinstance(item.this, exp.RowNumber)
        }
        for source, output in names.items():
            passed = self.tables[source[0]].firsts.get(source[1])
            if passed is not None and not self.node.args.get("joins"):
                partitions[output] = named((source[0], column) for column in passed)
        firsts = {output: key for output, key in partitions.items() if key is not None}

        found = {key for key in map(named, keys) if key is not None}
        for condition in conjuncts(self.node.args.get("qualify")):
            found |= self.kept_first(condition, named, firsts)
        if self.node.args.get("group") or self.only_aggregates():
            grouped = self.grouped(sources, expressions)
            found = set() if grouped is None else {grouped}
        if self.node.args.get("distinct"):
            # A constant tells no two rows apart, so the other columns are already a key.
            found.add(frozenset(name for name, item in expressions.items() if not isinstance(item, exp.Literal)))
        if (limit := self.node.args.get("limit")) and limit.expression == exp.Literal.number(1):
            found = {frozenset()}
        return Uniqueness(found, firsts)

    def kept_first(self, condition: exp.Expression, named: Callable, firsts: dict[str, Key]) -> set[Key]:
        if not (isinstance(condition, exp.EQ) and condition.expression == exp.Literal.number(1)):
            return set()
        number = condition.this
        if isinstance(number, exp.Column) and number.name in firsts:
            return {firsts[number.name]}
        if isinstance(number, exp.Window) and isinstance(number.this, exp.RowNumber):
            key = named(self.owner(part) if isinstance(part, exp.Column) else None
                        for part in number.args.get("partition_by") or [])
            return set() if key is None else {key}
        return set()

    def only_aggregates(self) -> bool:
        return not self.node.args.get("group") and any(
            item.find(exp.AggFunc) and not item.find(exp.Window) for item in self.node.selects)

    def grouped(self, sources: dict[str, Name | None], expressions: dict[str, exp.Expression]) -> Key | None:
        group = self.node.args.get("group")
        if not group:
            return frozenset()
        outputs = list(expressions)
        if group.args.get("all"):
            return frozenset(name for name, item in expressions.items() if not item.find(exp.AggFunc))
        if any(group.args.get(form) for form in ("rollup", "cube", "grouping_sets")):
            return None
        key = set()
        for item in group.expressions:
            if isinstance(item, exp.Literal) and not item.is_string:
                key.add(outputs[int(item.name) - 1])
                continue
            source = self.owner(item) if isinstance(item, exp.Column) else None
            matches = [name for name in outputs if (source and sources[name] == source) or expressions[name] == item]
            if not matches and isinstance(item, exp.Column) and item.name in expressions:
                matches = [item.name]
            if not matches:
                return None
            key.add(matches[0])
        return frozenset(key)

    def repeats_are_harmless(self) -> bool:
        """Whether the `select` gives the same result when a joined row comes twice."""
        if self.node.args.get("distinct"):
            return True
        if not self.node.args.get("group"):
            return False
        aggregates = [found for item in self.node.selects for found in item.find_all(exp.AggFunc)]
        return all(
            isinstance(found, SAFE_TO_REPEAT)
            or (isinstance(found, exp.Count) and isinstance(found.this, exp.Distinct))
            for found in aggregates
        )
