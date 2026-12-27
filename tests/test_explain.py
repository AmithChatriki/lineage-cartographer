"""The explanation step with a stand-in for Claude. No test calls the API."""

import json
from types import SimpleNamespace as Given

import pytest
from conftest import RAW, manifest, model, table

from cartographer.budget import Budget, LimitReached, cost
from cartographer.explain import Claim, NoAnswer, ask, explain, most_cost, read_claims, verdict, writing_request
from cartographer.grounding import problems
from cartographer.manifest import read
from cartographer.project import trace_project

SQL = '''select o.id, o.amount as paid

from "db"."raw"."orders" as o
join "db"."raw"."people" as p on o.person_id = p.id
where o.status = 'paid\''''


@pytest.fixture
def shop():
    parents = {"nodes": [f"seed.shop.{name}" for name in RAW]}
    project = read(manifest(*(table(name, columns) for name, columns in RAW.items()),
                            model("payments", SQL, depends_on=parents)))
    return project.nodes["model.shop.payments"], None, project, trace_project(project)["model.shop.payments"]


def text(words: str, *cited: tuple[int, int]) -> Given:
    return Given(type="text", text=words, citations=[
        Given(start_block_index=start, end_block_index=end) for start, end in cited] or None)


class Client:
    """Answers every request the same way, and keeps what it was asked."""

    def __init__(self, *content: Given, stop_reason: str = "end_turn", tokens: tuple[int, int] = (1000, 200)):
        self.asked = []
        self.messages = Given(create=self.create)
        self.answer = Given(content=list(content), stop_reason=stop_reason,
                            usage=Given(input_tokens=tokens[0], output_tokens=tokens[1]))

    def create(self, **request) -> Given:
        self.asked.append(request)
        return self.answer


def test_blank_lines_are_left_out_and_citations_still_give_the_real_line(shop, tmp_path):
    client = Client(text("- "), text("Only paid orders are kept.", (3, 4)))
    answer = explain(client, Budget(tmp_path / "log"), *shop)
    blocks = client.asked[0]["messages"][0]["content"][0]["source"]["content"]
    assert len(blocks) == 4 and all(block["text"].strip() for block in blocks)
    assert answer.claims == [Claim("Only paid orders are kept.", (5,))]


def test_a_claim_gathers_the_citations_of_every_block_on_its_line():
    content = [Given(type="thinking"), text("- One "), text("fact", (0, 1)), text(" in two parts.", (2, 4)),
               text("\n- "), text("Another.", (4, 5)), text("\n- Not cited.\n")]
    assert read_claims(content, [1, 3, 4, 5, 9]) == [
        Claim("One fact in two parts.", (1, 4, 5)), Claim("Another.", (9,)), Claim("Not cited.", ()),
    ]


def test_claude_is_given_the_resolved_links(shop):
    request, _ = writing_request(*shop)
    given = request["messages"][0]["content"][1]["text"]
    assert "paid: value from orders.amount" in given
    assert "rows chosen by: orders.person_id, orders.status, people.id" in given


@pytest.mark.parametrize("claim, expected", [
    (Claim("Only orders whose `status` is `paid` are kept.", (5,)), []),
    (Claim("`paid` is `orders.amount`.", (1,)), []),
    (Claim("Only paid orders are kept.", ()), ["cites no line"]),
    (Claim("It uses `placed_at`.", (1,)), ["names placed_at, which is not in the cited lines or the links"]),
    (Claim("It uses the birth_date.", (1,)), ["names birth_date, which is not in the cited lines or the links"]),
    (Claim("It reads `people.email`.", (4,)), [
        "names email, which is not in the cited lines or the links", "names people.email, which no link leads to"]),
])
def test_names_have_to_be_in_the_cited_lines_or_the_links(shop, claim, expected):
    assert problems(claim, *shop) == expected


def test_the_judge_sees_only_the_claim_and_its_lines(tmp_path):
    client = Client(text(json.dumps({"why": "No.", "supported": False})))
    judged = verdict(client, Budget(tmp_path / "log"), Claim("It is paid.", (5,)), SQL.splitlines())
    assert judged == {"why": "No.", "supported": False}
    assert client.asked[0]["messages"][0]["content"] == (
        "Statement:\nIt is paid.\n\nCited lines:\n5: where o.status = 'paid'")


def test_spending_stops_before_the_limit_and_is_remembered(tmp_path):
    request = {"max_tokens": 2000}
    client, log = Client(tokens=(1000, 2000)), tmp_path / "log"
    ask(client, Budget(log), request)
    assert Budget(log).spent == cost(1000, 2000)
    with pytest.raises(LimitReached):
        ask(client, Budget(log, limit=cost(1000, 2000) + most_cost(request) * 0.9), request)
    assert len(client.asked) == 1


def test_a_call_that_breaks_off_counts_as_spent_in_full(tmp_path):
    def fail(**_):
        raise ConnectionError
    budget, request = Budget(tmp_path / "log"), {"max_tokens": 2000}
    with pytest.raises(NoAnswer, match="failed"):
        ask(Given(messages=Given(create=fail)), budget, request)
    assert budget.spent == most_cost(request) and budget.held == 0


@pytest.mark.parametrize("reason", ["max_tokens", "refusal"])
def test_half_an_answer_is_not_used(tmp_path, reason):
    with pytest.raises(NoAnswer, match=reason):
        ask(Client(text("- Half"), stop_reason=reason), Budget(tmp_path / "log"), {"max_tokens": 2000})
