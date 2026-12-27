import { element } from "./element.js";

const byId = id => document.getElementById(id);
const FIRST = { tuva: ["core__patient", "age_group"], nba: ["nba_results_log", "losing_team"] };
const RISKS = {
  "personal data in a mart": "Personal data in a table that people read directly",
  "model without tests": "Tables with checks missing",
  "fan-out join": "Joins that may count the same thing twice",
};
const SHOWN = 5;
const LARGEST = 200e6;

/** The part of the page where the tool runs live, on an example or on the visitor's own file. */
export function setUpOwn(showRoute) {
  const parts = { map: byId("own-map"), key: byId("own-key"), stop: byId("own-stop") };
  let tables = [], ask;

  const say = (words, busy = false) => {
    byId("status").textContent = words;
    byId("status").toggleAttribute("data-busy", busy);
  };
  const chosen = () => tables.find(table => table.label === byId("table").value.trim());

  const open = async (project, first) => {
    ask ??= startEngine(say);
    byId("results").hidden = true;
    say("Starting Python in your browser. The first time, this downloads about 7 MB.", true);
    try {
      const { error, models, tables: found } = await ask("open", project);
      if (error) return say(error);
      const seen = new Map();
      found.forEach(({ name }) => seen.set(name, (seen.get(name) ?? 0) + 1));
      tables = found.map(table => ({ ...table, label: seen.get(table.name) > 1 ? table.id : table.name }));
      byId("tables").replaceChildren(...tables.map(({ label }) => element("option", { value: label })));
      const start = first ? tables.find(({ name }) => name === first[0]) : tables.find(({ columns }) => columns.length);
      byId("table").value = start?.label ?? "";
      offerColumns(first?.[1]);
      byId("results").hidden = false;
      say(`Done. All ${models} tables were traced here, in your browser.`);
      showRisks(await ask("flags"));
      if (byId("column").value) await trace("back");
    } catch (error) {
      say(`The tool stopped: ${error.message}`);
    }
  };

  const offerColumns = column => {
    const columns = chosen()?.columns ?? [];
    byId("column").replaceChildren(...columns.map(name => element("option", { value: name, selected: name === column }, name)));
    byId("column-help").textContent = !chosen() ? "Pick a table from the list first."
      : columns.length ? "" : "The project lists no columns for this table.";
    for (const button of [byId("back"), byId("on")]) button.disabled = !columns.length;
  };

  const trace = async direction => {
    byId("back").setAttribute("aria-pressed", String(direction === "back"));
    byId("on").setAttribute("aria-pressed", String(direction === "on"));
    const column = byId("column").value;
    const route = await ask("route", { id: chosen().id, column, direction });
    const others = route.stops.length - 1;
    byId("finding").textContent = !others
      ? direction === "back" ? `${column} starts in this table. Nothing comes before it.` : `Nothing else in the project uses ${column}.`
      : direction === "back" ? `${column} passes through ${count(others, "table")} before it gets here.`
        : `A change to ${column} reaches ${count(others, "table")}.`;
    byId("own-elsewhere").textContent = route.elsewhere.length
      ? `Links may be missing at ${count(route.elsewhere.length, "more table")}: ${route.elsewhere.map(([name, why]) => `${name} (${why.join(", ")})`).join("; ")}.`
      : "";
    showRoute(parts, route);
  };

  const guarded = direction => () => trace(direction).catch(error => say(`The tool stopped: ${error.message}`));
  byId("back").onclick = guarded("back");
  byId("on").onclick = guarded("on");
  byId("table").oninput = () => offerColumns();
  for (const button of document.querySelectorAll("[data-example]")) {
    button.onclick = () => open({ example: button.dataset.example }, FIRST[button.dataset.example]);
  }
  byId("file").onchange = async ({ target }) => {
    const [file] = target.files;
    if (file?.size > LARGEST) say("This file is over 200 MB, which is too much for a browser tab. The command line can read it.");
    else if (file) await open({ bytes: await file.arrayBuffer() });
    // So that choosing the same file again, once corrected, is noticed.
    target.value = "";
  };
}

const count = (number, what) => `${number} ${what}${number === 1 ? "" : "s"}`;

function showRisks(rules) {
  byId("risks").replaceChildren(...rules.map(({ rule, count: total, causes }) => element("details", {},
    element("summary", {}, `${RISKS[rule] ?? rule}: ${total}`),
    total === 0 ? element("p", {}, "None found.") : element("ul", {}, ...causes.slice(0, SHOWN).map(cause =>
      element("li", {}, `${cause.table}${cause.count > 1 ? ` and ${count(cause.count - 1, "more place")}` : ""}: ${cause.message}`))),
    causes.length > SHOWN && element("p", {}, `And ${causes.length - SHOWN} more. The command line lists them all.`))));
}

/** Starts the tracer and returns a way to ask it things. */
function startEngine(say) {
  // A worker started from a blob keeps this page's content policy. One started from its address would have none.
  const starter = new Blob([`import ${JSON.stringify(new URL("engine.js", import.meta.url).href)};`], { type: "text/javascript" });
  const worker = new Worker(URL.createObjectURL(starter), { type: "module" });
  const waiting = new Map();
  let calls = 0;
  worker.onmessage = ({ data }) => {
    if (data.news) return say(data.news, true);
    const { resolve, reject } = waiting.get(data.call);
    waiting.delete(data.call);
    if (data.failed) reject(new Error(data.failed));
    else resolve(data.answer);
  };
  worker.onerror = () => {
    waiting.forEach(({ reject }) => reject(new Error("Python did not start in this browser.")));
    waiting.clear();
  };
  return (ask, details = {}) => new Promise((resolve, reject) => {
    waiting.set(++calls, { resolve, reject });
    worker.postMessage({ call: calls, ask, ...details });
  });
}
