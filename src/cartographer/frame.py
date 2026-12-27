"""Adds to some cited lines of SQL the lines that say what they are part of.

`lr.winning_team` means little without the line that says which table `lr` is.
Those lines follow from the parsed query, so they are looked up and not asked of Claude.
"""

from itertools import pairwise

import sqlglot
from sqlglot import exp

SHORT_GAP = 3


def lines_of(part: exp.Expression) -> list[int]:
    """The lines on which the names in this part stand. Only names carry a line in the parsed query."""
    return [name.meta["line"] for name in part.find_all(exp.Identifier) if "line" in name.meta]


def frame(sql: str, dialect: str, cited: tuple[int, ...]) -> set[int]:
    """The lines that name the query step of each cited line, its tables and its column."""
    selects = []
    for select in sqlglot.parse_one(sql, dialect=dialect).find_all(exp.Select):
        step = select.find_ancestor(exp.CTE, exp.Subquery)
        named = lines_of(step.args["alias"]) if step and step.args.get("alias") else []
        within = lines_of(select) + (named if isinstance(step, exp.CTE) else [])
        if within:
            selects.append((max(within) - min(within), min(within), max(within), named, select))
    selects.sort(key=lambda found: found[:3])

    added = set()
    for line in cited:
        around = next(((named, select) for _, first, last, named, select in selects if first <= line <= last), None)
        if not around:
            continue
        named, select = around
        added.update(named)
        if select.args.get("from_"):
            added.update(lines_of(select.args["from_"].this)[:1])
        used = {column.table for column in select.find_all(exp.Column) if line in lines_of(column)}
        for join in select.args.get("joins") or []:
            if join.this.alias_or_name in used:
                added.update(lines_of(join.this)[:1])
        for output in select.expressions:
            if isinstance(output, exp.Alias) and min(lines_of(output)) <= line <= max(lines_of(output)):
                added.update(lines_of(output.args["alias"]))
    return added


def with_short_gaps(sql: str, shown: set[int]) -> set[int]:
    """Fills in up to three lines left out between two shown ones, such as a `union` or the rest of a list."""
    text = sql.splitlines()
    filled = set(shown)
    for first, second in pairwise(sorted(shown)):
        between = [number for number in range(first + 1, second) if text[number - 1].strip()]
        if len(between) <= SHORT_GAP:
            filled.update(between)
    return filled
