"""Puts the demo together in demo/dist: the page, the three routes, the browser's Python and the code it runs.

Run `npm ci --ignore-scripts` in this folder first.
"""

import json
import shutil
import tomllib
import zipfile
from importlib import metadata
from pathlib import Path

import sqlglot
from routes import route

from cartographer.manifest import Manifest, load
from cartographer.project import TracedModel, trace_project

HERE = Path(__file__).parent
REPO = HERE.parent
DIST = HERE / "dist"
PAGE = ("index.html", "style.css", "page.js", "element.js", "map.js", "draw.js", "stop.js", "own.js", "engine.js",
        "licenses.txt")
FONTS = {
    "barlow": ("barlow-latin-500-normal", "barlow-latin-600-normal"),
    "barlow-condensed": ("barlow-condensed-latin-600-normal", "barlow-condensed-latin-700-normal"),
    "ibm-plex-mono": ("ibm-plex-mono-latin-400-normal",),
}
BROWSER_PYTHON = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
RECORDED = REPO / "eval/results/explanations_held-out.json"
ITEMS = REPO / "eval/labels/explanation_items.jsonl"


def projects() -> dict[str, tuple[Manifest, dict[str, TracedModel]]]:
    opened = {name: load(REPO / f"projects/{name}/manifest.json.gz") for name in ("tuva", "nba")}
    return {name: (manifest, trace_project(manifest)) for name, manifest in opened.items()}


def stories() -> dict:
    """The three routes as the tracer finds them, with the hand-written words beside each stop."""
    words = tomllib.loads((HERE / "stories.toml").read_text())
    traced = projects()
    told = []
    for story in words["story"]:
        manifest, models = traced[story["project"]]
        id = next(node.id for node in manifest.nodes.values() if node.name == story["table"])
        found = route(id, story["column"], story["direction"], manifest, models)
        for stop in found["stops"]:
            stop["plain"] = words[story["project"]][stop["name"]]
        found["elsewhere"] = [[name, why, words["unsure"][name]] for name, why in found["elsewhere"]]
        told.append({**story, "route": found, "recorded": recorded(story)})
    return {"stories": told}


def recorded(story: dict) -> dict | None:
    """What Claude wrote about this column in the first held-out run, with the check's verdict on each statement."""
    items = [json.loads(line) for line in ITEMS.read_text().splitlines()]
    results = json.loads(RECORDED.read_text())
    for item in items:
        asked = (item["project"], item["model"].split(".")[-1], item["column"])
        if asked != (story["project"], story["table"], story["column"]):
            continue
        for answer in results["explanations"]:
            if answer["id"] == item["id"] and answer["run"] == 0:
                claims = [{"text": claim["text"], "lines": sorted({*claim["lines"], *claim["frame"]}),
                           "shown": claim["supported"] and not claim["problems"], "why": claim["why"]}
                          for claim in answer["claims"]]
                return {"model": results["model"], "date": results["date"], "claims": claims}
    return None


def zipped(target: Path, folder: Path, name: str) -> None:
    with zipfile.ZipFile(target, "a", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(folder.rglob("*.py")):
            archive.write(file, f"{name}/{file.relative_to(folder)}")


def license_of(package: str) -> str:
    return next(file.read_text() for file in metadata.files(package) if file.name == "LICENSE")


def build() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    (DIST / "fonts").mkdir(parents=True)
    (DIST / "python").mkdir()
    (DIST / "projects").mkdir()
    for name in PAGE:
        shutil.copy(HERE / name, DIST / name)
    packages = HERE / "node_modules"
    for family, files in FONTS.items():
        for file in files:
            shutil.copy(packages / "@fontsource" / family / "files" / f"{file}.woff2", DIST / "fonts")
        shutil.copy(packages / "@fontsource" / family / "LICENSE", DIST / "fonts" / f"{family}-license.txt")
    for file in BROWSER_PYTHON:
        shutil.copy(packages / "pyodide" / file, DIST / "python")
    code = DIST / "python" / "cartographer.zip"
    zipped(code, REPO / "src/cartographer", "cartographer")
    zipped(code, Path(sqlglot.__file__).parent, "sqlglot")
    with zipfile.ZipFile(code, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("sqlglot/LICENSE", license_of("sqlglot"))
        for name in ("routes.py", "live.py"):
            archive.write(HERE / name, name)
    for name in ("tuva", "nba"):
        # Without .gz, so that no server unpacks it on the way.
        shutil.copy(REPO / f"projects/{name}/manifest.json.gz", DIST / "projects" / f"{name}.manifest")
        shutil.copy(REPO / f"projects/{name}/LICENSE", DIST / "projects" / f"{name}-license.txt")
    (DIST / "stories.json").write_text(json.dumps(stories(), separators=(",", ":")))


if __name__ == "__main__":
    build()
    size = sum(file.stat().st_size for file in DIST.rglob("*") if file.is_file())
    print(f"Built {DIST.relative_to(REPO)}: {size / 1e6:.1f} MB")
