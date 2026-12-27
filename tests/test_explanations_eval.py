"""The scoring of explanations, run from end to end with a stand-in for Claude."""

import json
from types import SimpleNamespace as Given

import pytest
from explanations import ITEMS, Projects, judge_against_reader, read_jsonl, report, run

from cartographer.budget import Budget


@pytest.fixture(scope="module")
def projects() -> Projects:
    return Projects()


class Client:
    """Cites every line and names the first column. The judge accepts everything."""

    def __init__(self) -> None:
        self.messages = Given(create=self.create)

    @staticmethod
    def create(**request) -> Given:
        given = request["messages"][0]["content"]
        if given.startswith("Statement:"):
            answer = {"why": "", "supported": True}
        else:
            sql, _, links = given.partition("Resolved links:\n")
            lines = [int(line.partition(":")[0]) for line in sql.splitlines()[1:] if line]
            answer = {"facts": [{"lines": lines, "fact": f"It has `{links.partition(':')[0]}`."}]}
        return Given(content=[Given(type="text", text=json.dumps(answer))], stop_reason="end_turn",
                     usage=Given(input_tokens=1000, output_tokens=100))


def test_every_fact_points_at_lines_that_hold_something(projects):
    for item in read_jsonl(ITEMS):
        sql = projects.of(item)[0].sql.splitlines()
        assert len(item["facts"]) in (2, 3)
        assert all(sql[line - 1].strip() for fact in item["facts"] for line in fact["lines"])


def test_a_run_is_scored_and_priced(projects, tmp_path):
    budget = Budget(tmp_path / "log")
    results = json.loads(json.dumps(run("dev", Client(), budget, projects)))
    shown = report("dev", results)
    assert "Explanations written: 40 of 40 (100%)" in shown
    assert "Claims supported, by the judge: 40 of 40 (100%)" in shown
    assert "Required facts present: 110 of 110 (100%)" in shown
    assert budget.spent == pytest.approx((80 + len(results["broken"])) * 0.00015)


def test_the_judge_is_held_against_the_second_reader(projects, tmp_path, monkeypatch):
    monkeypatch.setattr("explanations.RESULTS", tmp_path)
    said = judge_against_reader(Client(), Budget(tmp_path / "log"), projects)
    assert "agree on 121 of 136" in said and "alone accepts 15" in said
    assert len(json.loads((tmp_path / "judge_dev.json").read_text())) == 15
