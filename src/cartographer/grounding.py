"""Checks an explanation by rule: does it cite lines, and are the names it uses really there?"""

import re

from cartographer.explain import Claim
from cartographer.manifest import Manifest, Node
from cartographer.project import TracedModel

IN_BACKTICKS = re.compile(r"`([^`]+)`")
# A word with an underscore is a name, whether or not it was put in backticks.
NAME = re.compile(r"\w*[a-zA-Z0-9]_\w+")
QUALIFIED = re.compile(r"(\w+)\.(\w+)")
WORD = re.compile(r"\w+")


def problems(claim: Claim, node: Node, column: str | None, manifest: Manifest, model: TracedModel) -> list[str]:
    if not claim.lines:
        return ["cites no line"]
    sql = node.sql.splitlines()
    cited = " ".join(sql[number - 1] for number in claim.lines)
    links = {
        (manifest.nodes[edge.upstream].name.lower(), edge.column.lower())
        for trace in (*model.columns.values(), model.rows, *([model.column(column)] if column else []))
        for edge in trace.edges
    }
    known = {word.lower() for word in WORD.findall(cited)} | {name for link in links for name in link}
    known |= {node.name.lower(), (column or "").lower()}

    found = []
    quoted = IN_BACKTICKS.findall(claim.text)
    for name in sorted({word for text in quoted for word in WORD.findall(text)} | set(NAME.findall(claim.text))):
        if name.lower() not in known:
            found.append(f"names {name}, which is not in the cited lines or the links")
    upstream = {manifest.nodes[id].name.lower() for id in node.depends_on if id in manifest.nodes}
    for table, name in QUALIFIED.findall(claim.text):
        if table.lower() in upstream and (table.lower(), name.lower()) not in links:
            found.append(f"names {table}.{name}, which no link leads to")
    return found
