"""Reads a dbt manifest into the models and tables that the tracer needs."""

import gzip
import json
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from pathlib import Path

TESTED_SCHEMAS = ("v12",)
# Where dbt's adapter and sqlglot's dialect have different names.
DIALECTS = {"sqlserver": "tsql", "synapse": "tsql", "fabric": "tsql"}
TABLES = ("model", "seed", "snapshot", "source")


class ManifestError(Exception):
    """The file cannot be used, with what to do about it."""


@dataclass(frozen=True)
class Node:
    id: str
    name: str
    type: str
    relation: str | None
    ephemeral: bool
    language: str
    sql: str | None
    declared_columns: tuple[str, ...]
    depends_on: tuple[str, ...]


@dataclass
class Manifest:
    dialect: str
    nodes: dict[str, Node] = field(default_factory=dict)

    def models(self) -> list[Node]:
        """Every model, each after the models it reads."""
        graph = {
            node.id: [parent for parent in node.depends_on if parent in self.nodes]
            for node in self.nodes.values()
        }
        ordered = (self.nodes[id] for id in TopologicalSorter(graph).static_order())
        return [node for node in ordered if node.type == "model"]


def load(path: Path) -> Manifest:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as handle:
        return read(json.load(handle))


def read(raw: dict) -> Manifest:
    metadata = raw.get("metadata", {})
    schema = metadata.get("dbt_schema_version", "").rpartition("/")[2].removesuffix(".json")
    if schema not in TESTED_SCHEMAS:
        raise ManifestError(
            f"This manifest uses schema {schema or 'unknown'}. "
            f"Tested schemas: {', '.join(TESTED_SCHEMAS)}."
        )
    adapter = metadata.get("adapter_type") or ""
    manifest = Manifest(DIALECTS.get(adapter, adapter))
    for raw_node in [*raw["nodes"].values(), *raw.get("sources", {}).values()]:
        if raw_node["resource_type"] in TABLES:
            node = read_node(raw_node)
            manifest.nodes[node.id] = node

    sql_models = [n for n in manifest.nodes.values() if n.type == "model" and n.language == "sql"]
    if sql_models and not any(node.sql for node in sql_models):
        raise ManifestError(
            "This manifest holds no compiled SQL. `dbt parse` leaves it out: "
            "run `dbt compile` and use the target/manifest.json it writes."
        )
    return manifest


def read_node(raw: dict) -> Node:
    return Node(
        id=raw["unique_id"],
        name=raw["name"],
        type=raw["resource_type"],
        relation=raw.get("relation_name"),
        ephemeral=raw.get("config", {}).get("materialized") == "ephemeral",
        language=raw.get("language", "sql"),
        sql=raw.get("compiled_code"),
        declared_columns=tuple(raw.get("columns", {})),
        depends_on=tuple(raw.get("depends_on", {}).get("nodes", ())),
    )
