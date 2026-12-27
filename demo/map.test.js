import assert from "node:assert/strict";
import { test } from "node:test";
import { bend, place, readingOrder } from "./map.js";

const route = (direction, asked, ...legs) => {
  const ids = new Set(legs.flatMap(([from, to]) => [from, to]));
  return {
    direction, asked,
    stops: [...ids].map(id => ({ id })),
    legs: legs.map(([from, to, kind = "value"]) => ({ from, to, kind })),
  };
};

const twoFiles = route("back", "end", ["a1", "a2"], ["a2", "a3"], ["a3", "end"], ["b1", "end"]);

test("a route is read one line at a time, and the table that was asked about comes last", () => {
  assert.deepEqual(readingOrder(twoFiles), ["a1", "a2", "a3", "b1", "end"]);
});

test("two lines that meet get a lane each, with the last stop between them", () => {
  const { lanes, columns } = place(twoFiles);
  assert.deepEqual(["a1", "a2", "a3"].map(id => lanes.get(id)), [0, 0, 0]);
  assert.equal(lanes.get("b1"), 1);
  assert.equal(lanes.get("end"), 0.5);
  assert.equal(columns.get("b1"), 0);
  assert.equal(columns.get("end"), 3);
});

test("no two stops share a place, and every line runs forwards", () => {
  const fan = route("on", "s", ["s", "m"], ["m", "x"], ["m", "y"], ["m", "z"], ["x", "w"], ["m", "w"]);
  const { lanes, columns } = place(fan);
  const places = [...lanes.keys()].map(id => `${columns.get(id)},${lanes.get(id)}`);
  assert.equal(new Set(places).size, places.length);
  for (const { from, to } of fan.legs) assert.ok(columns.get(from) < columns.get(to));
});

test("a line that skips a stop goes round it", () => {
  const corners = bend([0, 0], [200, 0], [[100, 0]], 50);
  assert.equal(corners.length, 4);
  assert.notEqual(corners[1][1], 0);
  assert.deepEqual(bend([0, 0], [200, 0], [], 50), [[0, 0], [200, 0]]);
});
