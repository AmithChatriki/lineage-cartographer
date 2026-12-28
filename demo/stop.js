import { breakable, element } from "./element.js";
import { readingOrder } from "./map.js";

const AROUND = 2;
const FULL_BELOW = 16;
const USED = {
  cited: "The lines that Claude points to",
  value: "The value passes through here",
  condition: "Used here to decide something",
  row: "Used here to choose or group rows",
};
const NO_CODE = {
  file: "This is a file, so there is no code to read. The data starts here.",
  source: "The data starts here, outside the project, so there is no code to read.",
  snapshot: "This is a snapshot, a saved copy of an earlier state. The tool does not read how it is made.",
  python: "This step is written in Python. The tool reads only SQL, so it can't say what happens inside.",
};

/** Fills `box` with one stop: what it is, in plain words if there are any, beside the code that the route uses. */
export function showStop(box, route, id, go) {
  const order = readingOrder(route);
  const at = order.indexOf(id);
  const stop = route.stops.find(stop => stop.id === id);
  const columns = stop.columns.map(([name]) => name).filter(Boolean);
  const move = (to, words, main) => order[to] && order.length > 1
    && element("button", { type: "button", class: main ? "move main" : "move", onclick: () => go(order[to]) }, words);
  const last = at === order.length - 1;
  box.classList.toggle("alone", !stop.sql);
  box.replaceChildren(
    element("div", { class: "about" },
      element("h3", {}, ...(stop.plain ? [stop.plain.name] : breakable(stop.name))),
      stop.plain && element("p", {}, stop.plain.text),
      element("dl", {},
        ...(stop.plain ? pair("Name in the code", breakable(stop.name)) : []),
        ...(columns.length ? pair(columns.length > 1 ? "Columns" : "Column", breakable(listed(columns))) : []),
        ...(stop.gaps.length && stop.what !== "python" ? pair("Not certain here", [`It reads ${stop.gaps.join(" and ")}.`]) : [])),
      !stop.sql && element("p", { class: "nocode" }, NO_CODE[stop.what] ?? "There is no SQL for this table in the file."),
      element("p", { class: "moves" }, move(at - 1, "Previous stop"),
        last ? move(0, "Back to the start", true) : move(at + 1, "Next stop", true),
        element("span", {}, `Stop ${at + 1} of ${order.length}`))),
    ...(stop.sql ? [code(stop.sql, stop.lines)] : []));
}

function pair(term, words) {
  return [element("dt", {}, term), element("dd", {}, ...words)];
}

function listed(columns) {
  return columns.length > 6 ? `${columns.slice(0, 5).join(", ")} and ${columns.length - 5} more` : columns.join(", ");
}

/** The SQL with the lines that matter lit, and the long stretches between them folded away. */
export function code(sql, lines) {
  const kinds = new Map();
  for (const kind of ["cited", "row", "condition", "value"]) (lines[kind] ?? []).forEach(line => kinds.set(line, kind));
  const all = sql.split("\n");
  const close = line => all.length <= FULL_BELOW || [...kinds.keys()].some(lit => Math.abs(lit - line) <= AROUND)
    || (!kinds.size && line <= FULL_BELOW);
  // A single line left between two shown stretches takes no more room than the words saying it is hidden.
  const near = line => close(line) || (line === 1 || close(line - 1)) && (line === all.length || close(line + 1));
  const box = element("div", { class: "code" });
  const used = [...new Set(kinds.values())];
  const render = whole => {
    const rows = [];
    let folded = 0;
    const fold = () => {
      if (folded) rows.push(element("li", { class: "fold" }, `${folded} lines not shown`));
      folded = 0;
    };
    all.forEach((text, i) => {
      if (!whole && !near(i + 1)) return void folded++;
      fold();
      rows.push(element("li", { class: kinds.get(i + 1) ?? false, value: i + 1 },
        element("span", { class: "number" }, String(i + 1)), element("code", {}, text || " ")));
    });
    fold();
    const hidden = all.some((_, i) => !near(i + 1));
    box.replaceChildren(
      element("p", { class: "caption" }, ...(used.length
        ? used.sort().map(kind => element("span", { class: `lit ${kind}` }, USED[kind]))
        : ["The code that makes this table"])),
      element("ol", {}, ...rows),
      hidden && element("button", { type: "button", class: "more", onclick: () => render(!whole) },
        whole ? "Show only the lines that matter" : `Show all ${all.length} lines`));
  };
  render(false);
  return box;
}
