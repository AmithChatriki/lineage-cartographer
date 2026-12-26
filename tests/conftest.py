import pytest

from cartographer.manifest import read
from cartographer.project import trace_project

RAW = {"orders": ["id", "person_id", "amount", "status", "placed_at"], "people": ["id", "name", "email"]}


def table(name: str, columns: list[str], **extra) -> dict:
    return {
        "unique_id": f"seed.shop.{name}", "name": name, "resource_type": "seed",
        "relation_name": f'"db"."raw"."{name}"', "columns": {column: {} for column in columns}, **extra,
    }


def model(name: str, sql: str | None, **extra) -> dict:
    return {
        "unique_id": f"model.shop.{name}", "name": name, "resource_type": "model",
        "relation_name": f'"db"."main"."{name}"', "compiled_code": sql, "columns": {}, **extra,
    }


def manifest(*nodes: dict, schema: str = "v12") -> dict:
    return {
        "metadata": {
            "dbt_schema_version": f"https://schemas.getdbt.com/dbt/manifest/{schema}.json",
            "adapter_type": "duckdb",
        },
        "nodes": {node["unique_id"]: node for node in nodes},
        "sources": {},
    }


def test(node: str, name: str, *columns: str, **extra) -> dict:
    """A dbt test: `unique`, a combination of columns, or any other."""
    arguments = {"combination_of_columns": list(columns)} if name == "unique_combination_of_columns" else {}
    return {
        "unique_id": f"test.shop.{name}_{node}_{'_'.join(columns)}", "name": name, "resource_type": "test",
        "test_metadata": {"name": name, "kwargs": arguments}, "attached_node": node,
        "column_name": columns[0] if len(columns) == 1 else None, **extra,
    }


# pytest would otherwise collect the helper itself.
test.__test__ = False


class Traced:
    """One model traced over `orders`, `people` and `loose`, a seed that declares no columns."""

    def __init__(self, sql: str):
        seeds = [table(name, columns) for name, columns in RAW.items()] + [table("loose", [])]
        parents = [seed["unique_id"] for seed in seeds]
        project = manifest(*seeds, model("m", sql, depends_on={"nodes": parents}))
        self.model = trace_project(read(project))["model.shop.m"]
        self.columns = list(self.model.columns)

    def __getitem__(self, column: str) -> set[str]:
        return self.show(self.model.columns[column])

    @property
    def rows(self) -> set[str]:
        return self.show(self.model.rows)

    @staticmethod
    def show(trace) -> set[str]:
        return {f"{e.kind} {e.upstream.split('.')[-1]}.{e.column}" for e in trace.edges}


@pytest.fixture
def trace():
    return Traced
