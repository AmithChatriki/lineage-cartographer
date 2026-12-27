import pytest
from conftest import manifest, model, table

from cartographer.edges import Status
from cartographer.manifest import ManifestError, read
from cartographer.project import trace_project


def after(*names: str) -> dict:
    return {"nodes": [f"model.shop.{name}" for name in names]}


def test_a_star_passes_through_models_whatever_order_they_come_in():
    project = manifest(
        model("b", 'select * from "db"."main"."a"', depends_on=after("a")),
        model("a", 'select id as person from "db"."raw"."people"', depends_on={"nodes": ["seed.shop.people"]}),
        table("people", ["id"]),
    )
    edges = trace_project(read(project))["model.shop.b"].columns["person"].edges
    assert [(edge.upstream, edge.column) for edge in edges] == [("model.shop.a", "person")]


def test_tracing_stops_at_a_model_that_dbt_pasted_in():
    project = manifest(
        table("people", ["id"]),
        model("tidy", 'select id as person from "db"."raw"."people"', relation_name=None,
              config={"materialized": "ephemeral"}, depends_on={"nodes": ["seed.shop.people"]}),
        model("m", 'with __dbt__cte__tidy as (select id as person from "db"."raw"."people") '
                   "select person from __dbt__cte__tidy", depends_on=after("tidy")),
    )
    edges = trace_project(read(project))["model.shop.m"].columns["person"].edges
    assert [(edge.upstream, edge.column) for edge in edges] == [("model.shop.tidy", "person")]


@pytest.mark.parametrize("node", [
    model("m", "select from where", columns={"a": {}}),
    model("m", None, columns={"a": {}}, language="python"),
])
def test_a_model_that_cannot_be_read_keeps_its_declared_columns_unresolved(node):
    readable = model("other", "select 1 as one")
    traced = trace_project(read(manifest(node, readable)))["model.shop.m"]
    assert traced.columns["a"].status is Status.UNRESOLVED
    assert traced.incomplete


def test_a_manifest_without_compiled_sql_says_how_to_get_one():
    with pytest.raises(ManifestError, match="dbt compile"):
        read(manifest(model("m", None)))


def test_an_untested_manifest_schema_is_refused():
    with pytest.raises(ManifestError, match="v99"):
        read(manifest(model("m", "select 1 as one"), schema="v99"))
