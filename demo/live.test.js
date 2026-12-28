// Runs the built demo's own Python under Node, with code made from strings forbidden as the page's policy forbids it.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "./dist/python/pyodide.mjs";

const dist = new URL("./dist/", import.meta.url);
const read = async path => new Uint8Array(await readFile(new URL(path, dist)));

const python = await loadPyodide({ indexURL: fileURLToPath(new URL("python/", dist)) });
python.unpackArchive(await read("python/cartographer.zip"), "zip");
const live = python.pyimport("live");
const open = (content, name) => {
  python.FS.writeFile(name, content);
  return JSON.parse(live.open_project(name));
};

test("the browser finds the same routes that the page shows ready-made", async () => {
  const { stories } = JSON.parse(await readFile(new URL("stories.json", dist)));
  for (const { project, route } of stories) {
    open(await read(`projects/${project}.manifest`), "manifest.json.gz");
    route.stops.forEach(stop => delete stop.plain);
    route.elsewhere = route.elsewhere.map(([name, why]) => [name, why]);
    assert.deepEqual(JSON.parse(live.route(route.asked, route.column, route.direction)), route);
  }
});

test("a file that is not a manifest gets an answer the visitor can act on", () => {
  const text = words => new TextEncoder().encode(words);
  assert.match(open(text("[1"), "manifest.json").error, /target\/manifest\.json/);
  assert.match(open(text("[]"), "manifest.json").error, /target\/manifest\.json/);
  assert.match(open(text('{"metadata": {}}'), "manifest.json").error, /schema unknown/);
});
