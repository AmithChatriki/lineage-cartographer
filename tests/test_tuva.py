"""The whole of Tuva, checked against the tables that DuckDB built from it."""

import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path

import pytest

from cartographer.manifest import load
from cartographer.project import trace_project

PROJECT = Path(__file__).parents[1] / "projects" / "tuva"


@pytest.fixture(scope="module")
def built() -> dict[str, list[str]]:
    """The columns of every model and seed, in order, as the warehouse reports them."""
    columns = defaultdict(list)
    with (PROJECT / "warehouse_columns.csv").open() as handle:
        for row in csv.DictReader(handle):
            columns[row["schema"], row["table"]].append(row["column"])
    nodes = json.loads(gzip.open(PROJECT / "manifest.json.gz").read())["nodes"]
    return {id: columns[n["schema"], n["alias"]] for id, n in nodes.items() if n["resource_type"] in ("model", "seed")}


@pytest.fixture(scope="module")
def traced():
    return trace_project(load(PROJECT / "manifest.json.gz"))


def test_every_model_has_the_columns_the_warehouse_built(traced, built):
    assert len(traced) == 309
    assert {id: list(model.columns) for id, model in traced.items()} == {id: built[id] for id in traced}


def test_no_link_points_at_a_column_that_does_not_exist(traced, built):
    links = {edge for model in traced.values() for t in (*model.columns.values(), model.rows) for edge in t.edges}
    assert [edge for edge in links if edge.column not in built[edge.upstream]] == []
