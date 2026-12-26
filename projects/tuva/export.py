"""Keeps the parts of Tuva's manifest that lineage reads, and the columns DuckDB built.

Usage: python export.py MANIFEST DUCKDB_FILE OUT_DIR
"""

import csv
import gzip
import json
import sys
from pathlib import Path

import duckdb

# Macros, docs and disabled nodes are more than half the file, and the compiled
# SQL already holds whatever the macros produced.
KEPT = ("metadata", "nodes", "sources", "exposures", "unit_tests")
# Differ on every build or name a folder on the machine that ran it.
VOLATILE_METADATA = ("generated_at", "invocation_id", "invocation_started_at", "run_started_at")


def trim(manifest: dict) -> dict:
    kept = {key: manifest[key] for key in KEPT}
    kept["metadata"] = {
        key: value for key, value in manifest["metadata"].items() if key not in VOLATILE_METADATA
    }
    for node in kept["nodes"].values():
        node.pop("root_path", None)
        node.pop("created_at", None)
    for test in kept["unit_tests"].values():
        test.pop("created_at", None)
    return kept


def main(manifest_path: str, database: str, out_dir: str) -> None:
    out = Path(out_dir)
    manifest = trim(json.loads(Path(manifest_path).read_text()))
    text = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
    # A fixed timestamp keeps the file identical when nothing in it changed.
    (out / "manifest.json.gz").write_bytes(gzip.compress(text.encode(), mtime=0))

    with duckdb.connect(database, read_only=True) as connection:
        rows = connection.execute(
            "select table_schema, table_name, ordinal_position, column_name, data_type"
            " from information_schema.columns order by 1, 2, 3"
        ).fetchall()
    with (out / "warehouse_columns.csv").open("w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["schema", "table", "position", "column", "type"])
        writer.writerows(rows)


if __name__ == "__main__":
    main(*sys.argv[1:])
