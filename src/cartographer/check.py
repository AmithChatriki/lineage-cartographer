"""Checks each claim before it is shown: by rule, then by a second call that sees only the claim and its lines."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from cartographer.budget import Budget
from cartographer.explain import MODEL, MOST_OUTPUT, Claim, ask, data, spent_on
from cartographer.grounding import problems
from cartographer.manifest import Manifest, Node
from cartographer.project import TracedModel

JUDGE = """You check whether lines of SQL support a statement about them.

You see one statement and some lines of the query that builds one table, in order, with their \
numbers. "..." marks lines that are left out. Read the lines as the SQL they come from, as a careful \
analyst would.

The statement is supported if the lines show everything it says. Harmless rewording is fine.

It is not supported if any part of it is wrong, or says something that these lines do not show, \
however likely it is. Judge what the statement says, and nothing more: do not turn it down only \
because a line that is left out could hold something else."""

VERDICT = {
    "type": "object",
    "properties": {"why": {"type": "string"}, "supported": {"type": "boolean"}},
    "required": ["why", "supported"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Checked:
    claim: Claim
    problems: list[str]
    supported: bool
    why: str
    cost: float

    @property
    def holds(self) -> bool:
        return self.supported and not self.problems


def judging_request(claim: Claim, node: Node) -> dict:
    sql = node.sql.splitlines()
    shown, last = [], None
    for number in claim.shown:
        if last and any(line.strip() for line in sql[last:number - 1]):
            shown.append("...")
        shown.append(f"{number}: {sql[number - 1]}")
        last = number
    asked = f"The query builds `{node.name}`.\n\nStatement:\n{claim.text}\n\nLines:\n"
    return {
        "model": MODEL,
        "max_tokens": MOST_OUTPUT,
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": VERDICT}},
        "system": JUDGE,
        "messages": [{"role": "user", "content": asked + "\n".join(shown)}],
    }


def judge(client: Any, budget: Budget, claim: Claim, node: Node) -> tuple[bool, str, float]:
    """Whether the lines support the claim, the reason, and what asking cost."""
    if not claim.lines:
        return False, "It cites no line.", 0.0
    message = ask(client, budget, judging_request(claim, node))
    answer = data(message)
    return answer["supported"], answer["why"], spent_on(message)


def check(client: Any, budget: Budget, claims: list[Claim], node: Node, column: str | None, manifest: Manifest,
          model: TracedModel) -> list[Checked]:
    def one(claim: Claim) -> Checked:
        return Checked(claim, problems(claim, node, column, manifest, model), *judge(client, budget, claim, node))

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, claims))
