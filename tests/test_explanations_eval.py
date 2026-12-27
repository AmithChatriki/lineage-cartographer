"""The scoring of explanations, run from end to end with a stand-in for Claude."""

import json
from types import SimpleNamespace as Given

import pytest
from explanations import ITEMS, RESULTS, Projects, agreement, judge_against_reader, read_jsonl, ready, report, run, sample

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
        if given.startswith("The query builds"):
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
    assert "Claims shown, because they pass both: 40 of 40 (100%)" in shown
    assert "Claims left out: 0 of 40 (0%)" in shown and "lose one or more claims: 0 of 40 (0%)" in shown
    assert "Required facts present in what is shown: 110 of 110 (100%)" in shown
    assert budget.spent == pytest.approx((80 + len(results["broken"])) * 0.00015)


def test_the_judge_is_held_against_the_second_reader(projects, tmp_path, monkeypatch):
    monkeypatch.setattr("explanations.RESULTS", tmp_path)
    said = judge_against_reader(Client(), Budget(tmp_path / "log"), projects)
    assert "agree on 258 of 296" in said and "alone accepts 38" in said
    assert len(json.loads((tmp_path / "judge_dev.json").read_text())) == 38


def test_the_reader_gets_no_hint_and_its_answers_are_matched_back(projects, tmp_path, monkeypatch):
    monkeypatch.setattr("explanations.READER", tmp_path / "to_read")
    monkeypatch.setattr("explanations.READ", tmp_path / "read")
    claims = [{"text": f"Claim {number}.", "lines": [3 + number % 3], "frame": [], "problems": [], "why": "",
               "supported": number < 70, "cost": 0} for number in range(110)]
    results = {"explanations": [{"id": "E11", "claims": claims}], "broken": []}
    sample(results)
    given = read_jsonl(tmp_path / "to_read")
    assert len(given) == 90 and all(set(row) == {"id", "claim", "lines"} for row in given)
    (tmp_path / "read").write_text("".join(
        json.dumps({"id": row["id"], "supported": int(row["claim"][6:-1]) < 100}) + "\n" for row in given))
    said = agreement(results)
    assert "the reader supports 60 of 60 (100%)" in said
    apart = sum(70 <= int(row["claim"][6:-1]) < 100 for row in given)
    assert f"agree on {90 - apart} of 90" in said


def test_a_claim_that_is_left_out_is_counted_and_its_fact_is_lost():
    [item] = [item for item in read_jsonl(ITEMS) if item["id"] == "E11"]
    first, second = ({"text": "", "lines": fact["lines"], "frame": [], "problems": [], "supported": True}
                     for fact in item["facts"][:2])
    results = {"model": "", "date": "", "broken": [], "explanations": [
        {"id": "E11", "run": 0, "cost": 0, "seconds": 1, "claims": [first, {**second, "supported": False}]}]}
    shown = report("dev", results)
    assert "Claims left out: 1 of 2 (50%)" in shown and "lose one or more claims: 1 of 1 (100%)" in shown
    assert f"Required facts present in what is shown: 1 of {len(item['facts'])}" in shown
    assert not ready(results)


@pytest.mark.parametrize("supported, caught, enough", [(9, 27, True), (8, 27, False), (9, 26, False)])
def test_the_held_out_items_wait_for_a_good_development_run(supported, caught, enough):
    [item] = [item for item in read_jsonl(ITEMS) if item["id"] == "E11"]
    lines = [line for fact in item["facts"] for line in fact["lines"]]
    claims = [{"lines": lines, "problems": [], "supported": number < supported} for number in range(10)]
    broken = [{"problems": [], "supported": number >= caught} for number in range(30)]
    assert ready({"explanations": [{"id": "E11", "claims": claims}], "broken": broken}) is enough


def test_the_published_held_out_scores_follow_from_the_saved_answers():
    results = json.loads((RESULTS / "explanations_held-out.json").read_text())
    said = agreement(results) + report("held-out", results)
    history = (RESULTS / "history.md").read_text()
    for score in ("59 of 60", "83 of 90", "218 of 243", "136 of 156", "29 of 30"):
        assert score in said and score in history
