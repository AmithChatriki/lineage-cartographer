"""The scoring of explanations, run from end to end with a stand-in for Claude."""

import json
from types import SimpleNamespace as Given

import pytest
from explanations import ITEMS, Projects, read_jsonl, report, run

from cartographer.budget import Budget


@pytest.fixture(scope="module")
def projects() -> Projects:
    return Projects()


class Client:
    """Cites the first two lines and names the first column. The judge accepts everything."""

    def __init__(self) -> None:
        self.messages = Given(create=self.create)

    @staticmethod
    def create(**request) -> Given:
        content = request["messages"][0]["content"]
        if isinstance(content, str):
            answer = Given(type="text", text=json.dumps({"why": "", "supported": True}), citations=None)
        else:
            column = content[1]["text"].splitlines()[1].partition(":")[0]
            answer = Given(type="text", text=f"- It has `{column}`.",
                           citations=[Given(start_block_index=0, end_block_index=len(content[0]["source"]["content"]))])
        return Given(content=[answer], stop_reason="end_turn", usage=Given(input_tokens=1000, output_tokens=100))


def test_every_fact_points_at_lines_that_hold_something(projects):
    for item in read_jsonl(ITEMS):
        sql = projects.of(item)[0].sql.splitlines()
        assert len(item["facts"]) in (2, 3)
        assert all(sql[line - 1].strip() for fact in item["facts"] for line in fact["lines"])


def test_a_run_is_scored_and_priced(projects, tmp_path):
    budget = Budget(tmp_path / "log")
    results = json.loads(json.dumps(run("dev", Client(), budget, projects)))
    shown = report("dev", results)
    assert "Explanations written: 20 of 20 (100%)" in shown
    assert "Claims supported, by the judge: 20 of 20 (100%)" in shown
    assert "Required facts present: 55 of 55 (100%)" in shown
    assert budget.spent == pytest.approx((40 + len(results["broken"])) * 0.00015)
