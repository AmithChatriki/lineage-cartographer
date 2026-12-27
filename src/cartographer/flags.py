"""Three rules that point at a risk: personal data in a mart, a missing test, a join that may multiply rows.

Each flag says what was seen and why it matters. None of them says that
something is wrong: that is for whoever knows the project to decide.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from fnmatch import fnmatch
from pathlib import PurePosixPath

from cartographer.edges import Form, Kind
from cartographer.manifest import Manifest, Node
from cartographer.project import TracedModel

MART_FOLDERS = {"mart", "marts"}

# Names that hold personal data in most projects. The project's own marks on a column win over these.
PERSONAL_NAMES = {
    "a name": r"(first|last|middle|full|maiden|given|family|sur|person|patient|customer|user|employee|contact|member)_?name",
    "an email address": r"e?_?mail(_address)?|email_\w*address",
    "a phone number": r"(\w+_)?(phone|telephone|mobile|fax)(_(number|no|num))?",
    "an address": r"((street|home|mailing|billing|shipping|postal)_)?address(_line)?(_?\d)?",
    "a date of birth": r"birth_?(date|day)|date_of_birth|dob",
    "a national identifier": r"ssn|social_security(_(number|no))?|passport(_(number|no))?|national_id",
    "an IP address": r"ip(_address)?",
}
PATTERNS = {what: re.compile(rf"(\w+_)?({pattern})", re.I) for what, pattern in PERSONAL_NAMES.items()}


class Rule(StrEnum):
    PERSONAL = "personal data in a mart"
    UNTESTED = "model without tests"
    FAN_OUT = "fan-out join"


@dataclass(frozen=True)
class Flag:
    rule: Rule
    model: str
    message: str
    column: str | None = None
    line: int | None = None
    # Flags with the same cause have one fix, such as a uniqueness test on a table that many models join.
    cause: str = ""


@dataclass(frozen=True)
class Personal:
    """Personal data found in a column: what it is, where it started, and what is left of it."""

    what: str
    origin: tuple[str, str]
    form: Form


def marts(manifest: Manifest, patterns: tuple[str, ...] = ()) -> set[str]:
    """Models that people read directly: those matching the patterns, or those in a `marts` folder.

    A project with neither has its marts guessed: the models that no other model reads.
    """
    models = manifest.models()
    if patterns:
        return {m.id for m in models if any(fnmatch(m.path, pattern) for pattern in patterns)}
    in_folder = {m.id for m in models if MART_FOLDERS & set(PurePosixPath(m.path).parts)}
    if in_folder:
        return in_folder
    read = {parent for model in models for parent in model.depends_on}
    return {model.id for model in models if model.id not in read}


def personal_columns(manifest: Manifest, traced: dict[str, TracedModel]) -> dict[tuple[str, str], set[Personal]]:
    """Every column that holds personal data, found where it enters and followed along value links."""
    found: dict[tuple[str, str], set[Personal]] = {}

    def look(node: Node, column: str, by_name: bool) -> set[Personal]:
        marked = node.personal.get(column)
        if marked is not None:
            what = "data the project marks as personal"
        else:
            what = next((what for what, p in PATTERNS.items() if by_name and p.fullmatch(column)), None)
        return {Personal(what, (node.id, column), Form.KEPT)} if what and marked is not False else set()

    read = {(e.upstream, e.column) for m in traced.values() for t in m.columns.values() for e in t.edges}
    for id, column in read:
        if id not in traced and (hits := look(manifest.nodes[id], column, by_name=True)):
            found[id, column] = hits
    for id, model in traced.items():
        node = manifest.nodes[id]
        for column, trace in model.columns.items():
            if node.personal.get(column) is False:
                continue
            # Where the trace is broken, the column's own name is all there is to go by.
            hits = look(node, column, by_name=bool(trace.gaps))
            for edge in trace.edges:
                if edge.kind is Kind.VALUE:
                    for item in found.get((edge.upstream, edge.column), ()):
                        form = max(item.form, edge.form)
                        if form <= Form.HASHED:
                            hits.add(Personal(item.what, item.origin, form))
            if hits:
                found[id, column] = hits
    return found


def personal_in_marts(manifest: Manifest, traced: dict[str, TracedModel], in_marts: set[str]) -> Iterator[Flag]:
    for (id, column), hits in personal_columns(manifest, traced).items():
        if id not in in_marts:
            continue
        hit = min(hits, key=lambda h: (h.form, h.what, h.origin))
        origin = f"{manifest.nodes[hit.origin[0]].name}.{hit.origin[1]}"
        state = "holds" if hit.form is Form.KEPT else "holds a hash of"
        yield Flag(Rule.PERSONAL, id, f"{column} {state} {hit.what}, from {origin}", column, cause=f"{id}.{column}")


def untested(manifest: Manifest, in_marts: set[str]) -> Iterator[Flag]:
    tested = {test.node for test in manifest.tests}
    unique = {test.node for test in manifest.tests if test.unique}
    for model in manifest.models():
        if model.id not in tested:
            yield Flag(Rule.UNTESTED, model.id, "has no tests", cause=model.id)
        elif model.id in in_marts and model.id not in unique:
            yield Flag(Rule.UNTESTED, model.id, "is a mart, and no test says what makes a row unique",
                       cause=model.id)


def fan_outs(manifest: Manifest, traced: dict[str, TracedModel]) -> Iterator[Flag]:
    for id, model in traced.items():
        for join in model.fan_outs:
            joined = manifest.nodes[join.node].name if join.node else join.joined
            on = " and ".join(join.columns)
            reason = f"nothing shows that {joined} has one row for each {on}" if on \
                else f"the join to {joined} is not on plain columns"
            # Two inner queries can share a name, so those are only grouped within their model.
            cause = f"{join.node or f'{id}.{join.joined}'} on {' and '.join(sorted(join.columns))}"
            yield Flag(Rule.FAN_OUT, id, f"may multiply rows: {reason}", line=join.line, cause=cause)


def find_flags(manifest: Manifest, traced: dict[str, TracedModel], mart_patterns: tuple[str, ...] = ()) -> list[Flag]:
    in_marts = marts(manifest, mart_patterns)
    return [
        *personal_in_marts(manifest, traced, in_marts),
        *untested(manifest, in_marts),
        *fan_outs(manifest, traced),
    ]
