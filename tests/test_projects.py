"""Both public projects as a whole, checked against the tables that DuckDB built from them."""

import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path

import pytest

from cartographer.manifest import load
from cartographer.project import trace_project

PROJECTS = Path(__file__).parents[1] / "projects"


@pytest.fixture(scope="module", params=["tuva", "nba"])
def project(request) -> Path:
    return PROJECTS / request.param


@pytest.fixture(scope="module")
def built(project) -> dict[str, list[str]]:
    """The columns of every table, in order, as the warehouse reports them.

    In lower case, because DuckDB ignores the case of a name.
    """
    columns = defaultdict(list)
    with (project / "warehouse_columns.csv").open() as handle:
        for row in csv.DictReader(handle):
            columns[row["schema"], row["table"]].append(row["column"].lower())
    manifest = json.loads(gzip.open(project / "manifest.json.gz").read())
    nodes = manifest["nodes"] | manifest["sources"]
    return {id: columns[n["schema"], n.get("alias") or n["identifier"]] for id, n in nodes.items()
            if n["resource_type"] in ("model", "seed", "source")}


@pytest.fixture(scope="module")
def traced(project):
    return trace_project(load(project / "manifest.json.gz"))


def test_every_model_called_complete_has_the_columns_the_warehouse_built(traced, built):
    complete = {id: [name.lower() for name in model.columns] for id, model in traced.items() if not model.incomplete}
    assert complete == {id: built[id] for id in complete}


def test_only_models_that_need_an_undeclared_table_or_python_are_incomplete(project, traced):
    incomplete = {id.split(".")[-1] for id, model in traced.items() if model.incomplete}
    assert incomplete == {
        "tuva": set(),
        "nba": {
            "nba_raw_team_ratings", "nba_raw_xf_series_to_seed", "nfl_raw_schedule", "nba_elo_history",
            "nba_elo_rollforward", "nba_results_log", "nfl_elo_rollforward",
            "nba_tiebreakers_optimized", "nfl_tiebreakers_optimized",
        },
    }[project.name]


def test_no_link_points_at_a_column_that_does_not_exist(traced, built):
    links = {edge for model in traced.values() for t in (*model.columns.values(), model.rows) for edge in t.edges}
    assert [edge for edge in links if edge.column.lower() not in built[edge.upstream]] == []
