import json
import sys

import pytest
from conftest import manifest, model, table

from cartographer.cli import main


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    path = tmp_path / "manifest.json"
    joined = 'select o.id, p.name from "db"."raw"."orders" as o join "db"."raw"."people" as p on o.person_id = p.id'
    parents = {"nodes": ["seed.shop.orders", "seed.shop.people"]}
    path.write_text(json.dumps(manifest(
        table("orders", ["id", "person_id"]), table("people", ["id", "name"]),
        model("first", joined, depends_on=parents), model("second", joined, depends_on=parents),
    )))

    def call(command: str, *rest: str) -> tuple[int, str, str]:
        monkeypatch.setattr(sys, "argv", ["cartographer", command, str(path), *rest])
        code = main()
        return code, *capsys.readouterr()
    return call


def test_trace_shows_where_a_column_comes_from_and_on_which_line(run):
    code, out, _ = run("trace", "first", "NAME")
    assert code == 0
    assert out.startswith("first.name: resolved\n\nthe value comes from\n  people.name  (line 1)\n")
    assert "rows chosen by\n  orders.person_id  (line 1)\n  people.id  (line 1)" in out


def test_impact_lists_the_models_a_change_reaches(run):
    _, out, _ = run("impact", "people", "name")
    assert out.startswith("A change to people.name reaches 2 models.\n\nholds the value\n  first.name\n  second.name")


def test_flags_with_one_cause_are_shown_once(run):
    _, out, _ = run("flags")
    assert "fan-out join: 2, from 1 cause" in out
    assert "nothing shows that people has one row for each id  (2 times in 2 models, such as first)" in out


@pytest.mark.parametrize("asked, answer", [
    (("trace", "firs", "name"), "No table is called firs. Close: first"),
    (("trace", "first", "nickname"), "first has no column nickname. It has: id, name"),
])
def test_a_wrong_name_is_answered_with_the_right_ones(run, asked, answer):
    code, out, err = run(*asked)
    assert (code, out, err.strip()) == (1, "", answer)
