import { drawMap } from "./draw.js";
import { element } from "./element.js";
import { readingOrder } from "./map.js";
import { code, showStop } from "./stop.js";
import { setUpOwn } from "./own.js";

const byId = id => document.getElementById(id);

/** Shows a route: the map, its key and the first stop. */
export function showRoute({ map, key, stop }, route) {
  const go = id => {
    mark(id);
    showStop(stop, route, id, go);
  };
  const mark = drawMap(map, route, id => {
    go(id);
    // On a phone the map is taller than the screen, and what was tapped shows below it.
    if (stop.getBoundingClientRect().top > innerHeight - 160) stop.scrollIntoView();
  });
  const kinds = new Set(route.legs.map(leg => leg.kind));
  if (route.stops.some(stop => stop.gaps.length && !route.legs.some(leg => leg.to === stop.id))) kinds.add("unread");
  for (const item of key.children) item.hidden = !kinds.has(item.dataset.kind);
  go(readingOrder(route)[0]);
}

function setUpStories(stories) {
  const parts = { map: byId("map"), key: byId("key"), stop: byId("stop") };
  const buttons = stories.map((story, i) => element("button", { type: "button", onclick: () => tell(i) }, story.question));
  const tell = chosen => {
    const story = stories[chosen];
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === chosen)));
    byId("scene").textContent = story.scene;
    byId("answer").textContent = story.answer;
    byId("asked").textContent = story.asked;
    const parted = story.route.elsewhere;
    byId("elsewhere").textContent = parted.length
      ? `${parted.length} more tables might change too. The tool can't read enough of their code to be sure, so it names them instead of guessing: ${parted.map(([, , plain]) => plain).join(", ")}.`
      : "";
    showRoute(parts, story.route);
  };
  byId("questions").replaceChildren(...buttons);
  tell(0);
}

function setUpRecorded(stories) {
  const { recorded, route, left_out: reason } = stories.find(story => story.recorded);
  const day = new Date(`${recorded.date}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  byId("recorded-by").textContent = `Recorded on ${day} with ${recorded.model}, and shown word for word.`;
  const spoken = text => text.split("`").map((part, i) => i % 2 ? element("code", {}, part) : part);
  const cited = claim => `line${claim.lines.length > 1 ? "s" : ""} ${claim.lines.join(", ")}`;
  const listed = shown => recorded.claims.filter(claim => claim.shown === shown).map(claim =>
    element("li", {}, element("p", {}, ...spoken(claim.text), ` (${cited(claim)})`),
      !shown && element("p", { class: "why" }, reason)));
  byId("kept").replaceChildren(...listed(true));
  byId("left-out").replaceChildren(...listed(false));
  const { sql } = route.stops.find(stop => stop.id === route.asked);
  byId("recorded-code").replaceChildren(code(sql, { cited: [...new Set(recorded.claims.flatMap(claim => claim.lines))] }));
}

function drawScores() {
  for (const row of document.querySelectorAll(".dots")) {
    const dots = (number, kind) => Array.from({ length: number }, () => element("i", { class: kind }));
    row.append(...dots(Number(row.dataset.right), "right"), ...dots(Number(row.dataset.wrong), "wrong"));
  }
}

drawScores();
const { stories } = await (await fetch("stories.json")).json();
setUpStories(stories);
setUpRecorded(stories);
setUpOwn(showRoute);
