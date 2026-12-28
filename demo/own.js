import { element } from "./element.js";
import { readingOrder } from "./map.js";

const byId = id => document.getElementById(id);
const FIRST = {
  tuva: { back: ["core__patient", "age_group"], on: ["synthetic_data__patient", "birth_date"] },
  nba: { back: ["season_summary", "elo_rating"], on: ["nba_team_ratings", "elo_rating"] },
};
const RISKS = {
  "personal data in a mart": {
    title: "Personal data in final tables",
    why: "Names, birth dates and the like that reach a table people read directly. Check who can open it.",
  },
  "model without tests": {
    title: "Tables with checks missing",
    why: "No automatic check would notice a mistake here. A mart is a table that people read directly, so it should also be checked for repeated rows.",
  },
  "fan-out join": {
    title: "Joins that may count things twice",
    why: "When a table is matched with one that has repeats, each repeat adds a row, and totals come out too high.",
  },
};
const SHOWN = 5;
const LARGEST = 200e6;

/** The part of the page where the tool runs live, on an example or on the visitor's own file. */
export function setUpOwn(showRoute) {
  const parts = { map: byId("own-map"), key: byId("own-key"), stop: byId("own-stop") };
  let tables = [], first, direction, ask;

  const say = (words, busy = false) => {
    byId("status").textContent = words;
    byId("status").toggleAttribute("data-busy", busy);
  };
  const guarded = work => async (...given) => {
    try {
      await work(...given);
    } catch (error) {
      say(`The tool stopped: ${error.message}`);
    }
  };

  const open = guarded(async (project, starts) => {
    ask ??= startEngine(say);
    byId("results").hidden = true;
    say("Starting Python in your browser. The first time, this downloads about 7 MB.", true);
    const { error, models, tables: found } = await ask("open", project);
    if (error) return say(error);
    const seen = new Map();
    found.forEach(({ name }) => seen.set(name, (seen.get(name) ?? 0) + 1));
    tables = found.map(table => ({ ...table, label: seen.get(table.name) > 1 ? table.id : table.name }));
    first = starts;
    if (!tables.some(({ back }) => back.length)) return say("The tool found no link between two columns in this project.");
    for (const button of document.querySelectorAll("[data-example]")) {
      button.setAttribute("aria-pressed", String(button.dataset.example === project.example));
    }
    byId("results").hidden = false;
    say(`Done. All ${models} tables were traced here, in your browser.`);
    showRisks(await ask("flags"));
    await turn("back");
  });

  /** Changes what is asked, and offers only the tables and columns that have an answer to it. */
  const turn = async to => {
    direction = to;
    for (const id of ["back", "on"]) byId(id).setAttribute("aria-pressed", String(id === to));
    const answered = tables.filter(table => table[to].length);
    const [name, column] = first?.[to] ?? [];
    const start = answered.find(table => table.name === name) ?? answered[0];
    byId("table").replaceChildren(...answered.map(({ id, label }) => element("option", { value: id, selected: id === start.id }, label)));
    await offerColumns(column);
  };

  const offerColumns = async column => {
    const table = tables.find(({ id }) => id === byId("table").value);
    const columns = table[direction];
    byId("column").replaceChildren(...columns.map(name => element("option", { value: name, selected: name === column }, name)));
    const rest = table.all - columns.length;
    byId("listed").textContent = !rest ? ""
      : direction === "back" ? `${count(rest, "more column")} of this table ${rest === 1 ? "is" : "are"} not listed, because the tool found nothing that ${rest === 1 ? "it comes" : "they come"} from.`
        : `${count(rest, "more column")} of this table ${rest === 1 ? "is" : "are"} not listed, because the tool found no other table that uses ${rest === 1 ? "it" : "them"}.`;
    await trace();
  };

  const trace = async () => {
    const id = byId("table").value, column = byId("column").value;
    const route = await ask("route", { id, column, direction });
    // A slower answer to an earlier choice must not replace the map of a later one.
    if (id !== byId("table").value || column !== byId("column").value || route.direction !== direction) return;
    const others = readingOrder(route).filter(stop => stop !== id).map(stop => route.stops.find(({ id }) => id === stop));
    const starts = others.filter(stop => !route.legs.some(leg => leg.to === stop.id));
    byId("finding").textContent = direction === "back"
      ? `${column} is built through ${count(others.length, "earlier table")}, starting from ${names(starts)}.`
      : `A change to ${column} reaches ${count(others.length, "other table")}: ${names(others)}.`;
    byId("own-elsewhere").textContent = route.elsewhere.length
      ? `Links may be missing at ${count(route.elsewhere.length, "more table")}, where the tool can't read enough of the code: ${route.elsewhere.map(([name, why]) => `${name} (${why.join(", ")})`).join("; ")}.`
      : "";
    showRoute(parts, route);
  };

  byId("back").onclick = guarded(() => turn("back"));
  byId("on").onclick = guarded(() => turn("on"));
  byId("table").onchange = guarded(() => offerColumns());
  byId("column").onchange = guarded(trace);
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

function names(stops) {
  const all = stops.map(({ name }) => name);
  return all.length > 3 ? `${all.slice(0, 3).join(", ")} and ${all.length - 3} more` : all.join(" and ").replace(/ and (?=.* and )/, ", ");
}

function showRisks(rules) {
  byId("risks").replaceChildren(...rules.filter(({ count: total }) => total).map(({ rule, count: total, causes }) => {
    const list = element("ul");
    const show = found => found.map(cause => element("li", {},
      `${cause.table}${cause.count > 1 ? ` and ${count(cause.count - 1, "more place")}` : ""}: ${cause.message}`));
    list.append(...show(causes.slice(0, SHOWN)));
    const more = causes.length > SHOWN && element("button", {
      type: "button", class: "more", onclick: () => { list.append(...show(causes.slice(SHOWN))); more.remove(); },
    }, `Show ${causes.length - SHOWN} more`);
    return element("details", {}, element("summary", {}, `${RISKS[rule].title}: ${total}`),
      element("p", {}, RISKS[rule].why), list, more);
  }));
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
