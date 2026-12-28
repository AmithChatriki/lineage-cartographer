import json
import tomllib
from pathlib import Path

import pytest
from conftest import manifest, model, table
from routes import route, tables

from cartographer.edges import Kind
from cartographer.manifest import load, read
from cartographer.project import trace_project
from cartographer.route import route_back, route_on
from cartographer.walk import impact

DEMO = Path(__file__).parents[1] / "demo"


@pytest.fixture
def shop():
    """people -> staged -> report, where the age only decides a value and then only chooses rows."""
    project = read(manifest(
        table("people", ["id", "city", "age"]),
        model("staged", 'select id, city,\ncase when age > 18 then city end as adult_city\nfrom "db"."raw"."people"',
              depends_on={"nodes": ["seed.shop.people"]}),
        model("report", 'select city, adult_city as grown,\ncount(*) as n\nfrom "db"."main"."staged"\n'
                        'where adult_city is not null group by 1, 2',
              depends_on={"nodes": ["model.shop.staged"]}),
    ))
    return project, trace_project(project)


def legs(route) -> dict[tuple[str, str], tuple[str, dict[str, set[int]]]]:
    return {(leg.start.split(".")[-1], leg.end.split(".")[-1]): (str(leg.kind), {str(k): v for k, v in leg.lines.items()})
            for leg in route.legs}


def test_the_way_back_joins_the_tables_with_the_lines_that_use_the_column(shop):
    _, traced = shop
    assert legs(route_back("model.shop.report", "grown", traced)) == {
        ("people", "staged"): ("value", {"value": {2}, "condition": {2}}),
        ("staged", "report"): ("value", {"value": {1}}),
    }


def test_a_value_that_the_start_only_decided_is_not_drawn_as_its_value(shop):
    project, traced = shop
    found = legs(route_on("seed.shop.people", "age", project, traced))
    assert found["people", "staged"] == ("condition", {"condition": {2}})
    kind, lines = found["staged", "report"]
    assert kind == Kind.CONDITION
    assert lines["condition"] == {1}
    assert "value" not in lines


def test_every_stop_in_the_demo_has_words_and_no_words_are_left_over():
    words = tomllib.loads((DEMO / "stories.toml").read_text())
    used = {"tuva": set(), "nba": set()}
    for story in words["story"]:
        project = load(DEMO.parent / f"projects/{story['project']}/manifest.json.gz")
        id = next(node.id for node in project.nodes.values() if node.name == story["table"])
        found = route(id, story["column"], story["direction"], project, trace_project(project))
        used[story["project"]] |= {stop["name"] for stop in found["stops"]}
        json.dumps(found)
    assert {name: set(words[name]) for name in used} == used


def test_the_demo_says_how_many_tables_the_ratings_reach():
    words = tomllib.loads((DEMO / "stories.toml").read_text())
    story = next(story for story in words["story"] if story["direction"] == "on")
    project = load(DEMO.parent / "projects/nba/manifest.json.gz")
    found = route_on("source.sports_sims.nba.nba_team_ratings", "elo_rating", project, trace_project(project))
    assert len(found.stops) - 1 == 11
    assert story["answer"].startswith("Eleven ")


def test_the_demo_offers_exactly_the_columns_that_have_an_answer():
    project = load(DEMO.parent / "projects/nba/manifest.json.gz")
    traced = trace_project(project)
    offered = {choice["id"]: choice for choice in tables(project, traced)}
    # The file declares no columns: this one is known only from a table two steps on.
    assert "elo_rating" in offered["source.sports_sims.nba.nba_team_ratings"]["on"]
    assert sum(len(choice["on"]) for choice in offered.values()) > 100
    for id, choice in offered.items():
        listed = [*(traced[id].columns if id in traced else project.nodes[id].declared_columns), *choice["on"]]
        for column in listed:
            assert (column in choice["on"]) == bool(impact(id, column, project, traced).steps), (id, column)
            if id in traced:
                assert (column in choice["back"]) == (len(route_back(id, column, traced).stops) > 1), (id, column)
