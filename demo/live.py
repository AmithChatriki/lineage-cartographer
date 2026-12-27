"""Answers the page's questions about the project a visitor has open. It runs in their browser."""

import json
from pathlib import Path

import routes

from cartographer.manifest import ManifestError, load
from cartographer.project import trace_project

project = None


def open_project(path: str) -> str:
    global project
    try:
        manifest = load(Path(path))
    except ManifestError as error:
        return json.dumps({"error": str(error)})
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError, AttributeError, TypeError):
        return json.dumps({"error": "This is not a dbt manifest. It should be the file target/manifest.json."})
    traced = trace_project(manifest)
    if not traced:
        return json.dumps({"error": "This manifest has no models. Run dbt compile, then use target/manifest.json."})
    project = manifest, traced
    return json.dumps({"models": len(traced), "tables": routes.tables(*project)})


def route(id: str, column: str, direction: str) -> str:
    return json.dumps(routes.route(id, column, direction, *project))


def flags() -> str:
    return json.dumps(routes.flags(*project))
