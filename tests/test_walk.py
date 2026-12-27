from pathlib import Path

import pytest
from conftest import manifest, model, table

from cartographer.edges import Kind
from cartographer.manifest import load, read
from cartographer.project import trace_project
from cartographer.walk import impact, origins


def after(*ids: str) -> dict:
    return {"nodes": list(ids)}


@pytest.fixture
def shop():
    """people -> staged -> report, with `loose` declaring no columns."""
    project = read(manifest(
        table("people", ["id", "city", "age"]),
        table("loose", []),
        model("staged", 'select id, city, case when age > 18 then city end as adult_city from "db"."raw"."people"',
              depends_on=after("seed.shop.people")),
        model("report", 'select city, count(*) as n from "db"."main"."staged" where adult_city is not null group by 1',
              depends_on=after("model.shop.staged")),
        model("copied", 'select * from "db"."raw"."loose"', depends_on=after("seed.shop.loose")),
        model("kinds", 'select kind from "db"."main"."copied"', depends_on=after("model.shop.copied")),
    ))
    return project, trace_project(project)


def steps(walk) -> set[tuple[str, str | None, str]]:
    return {(step.node.split(".")[-1], step.column, str(step.kind)) for step in walk.steps}


def test_impact_follows_values_and_conditions_and_names_models_whose_rows_change(shop):
    project, traced = shop
    assert steps(impact("seed.shop.people", "age", project, traced)) == {
        ("staged", "adult_city", "condition"), ("report", None, "row"),
    }
    assert steps(impact("seed.shop.people", "city", project, traced)) == {
        ("staged", "city", "value"), ("staged", "adult_city", "value"), ("report", "city", "value"),
        ("report", None, "row"),
    }


def test_impact_follows_a_column_that_a_star_carries_on_unlisted(shop):
    project, traced = shop
    walk = impact("seed.shop.loose", "kind", project, traced)
    assert steps(walk) == {("copied", "kind", "value"), ("kinds", "kind", "value")}
    assert set(walk.unsure) == {"model.shop.copied"}


def test_origins_are_the_columns_that_no_model_made(shop):
    _, traced = shop
    assert steps(origins("model.shop.staged", "adult_city", traced)) == {
        ("people", "city", "value"), ("people", "age", "condition"),
    }


def test_walking_back_and_walking_on_agree():
    project = load(Path(__file__).parents[1] / "projects" / "nba" / "manifest.json.gz")
    traced = trace_project(project)
    back = {
        (step.node, step.column.lower(), step.kind, id, column)
        for id, node in traced.items() for column in node.columns
        for step in origins(id, column, traced).steps if step.node not in traced
    }
    on = {
        (start, name, step.kind, step.node, step.column)
        for start, name in {(row[0], row[1]) for row in back}
        for step in impact(start, name, project, traced).steps
        if step.kind is not Kind.ROW and step.column in traced[step.node].columns
    }
    assert len(back) > 500
    assert back == on
