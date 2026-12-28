import { breakable, element } from "./element.js";
import { bend, place, readingOrder } from "./map.js";

const NARROW = 860;
const SVG = "http://www.w3.org/2000/svg";

/** Draws the route in `box` and keeps it drawn when the width changes. Returns a function that marks a stop as the one being read. */
export function drawMap(box, route, pick) {
  let marked, width = 0;
  const redraw = () => {
    if (box.clientWidth === width) return;
    width = box.clientWidth;
    const shape = width < NARROW ? tall(route) : wide(route, width);
    box.replaceChildren(picture(route, shape, pick));
    mark(marked);
  };
  const mark = id => {
    marked = id;
    for (const button of box.querySelectorAll(".stop")) {
      button.toggleAttribute("aria-current", button.dataset.id === id);
      if (button.dataset.id === id) keepInView(box, button);
    }
  };
  box.observer?.disconnect();
  box.observer = new ResizeObserver(redraw);
  box.observer.observe(box);
  redraw();
  return mark;
}

function keepInView(box, button) {
  const left = button.offsetLeft, right = left + button.offsetWidth;
  if (left < box.scrollLeft || right > box.scrollLeft + box.clientWidth) box.scrollLeft = left - 40;
}

const unread = (route, stop) => stop.gaps.length > 0 && !route.legs.some(leg => leg.to === stop.id);

function wide(route, width) {
  const { columns, lanes, length, height } = place(route);
  const plain = Boolean(route.stops[0].plain);
  const start = route.stops.some(stop => unread(route, stop)) ? 64 : 16;
  const last = plain ? 132 : 170;
  const step = Math.max(plain ? 112 : 150, (width - start - last) / length);
  const lane = plain ? 116 : 148, top = lane - (plain ? 14 : 24);
  return {
    across: true, gap: lane / 2, room: step - 14, last,
    width: start + step * length + last,
    height: top + lane * (height - 1) + 32,
    at: new Map(route.stops.map(({ id }) => [id, [start + 8 + step * columns.get(id), top + lane * lanes.get(id)]])),
  };
}

function tall(route) {
  const { lanes, height } = place(route);
  const row = 66, lane = 34;
  const order = readingOrder(route);
  return {
    across: false, gap: lane / 2, label: 22 + lane * height,
    height: row * order.length + 8,
    at: new Map(order.map((id, i) => [id, [18 + lane * lanes.get(id), 30 + row * i]])),
  };
}

function picture(route, shape, pick) {
  const drawing = document.createElementNS(SVG, "svg");
  drawing.setAttribute("aria-hidden", "true");
  const stops = new Map(route.stops.map(stop => [stop.id, stop]));
  const turn = ([x, y]) => shape.across ? [x, y] : [y, x];
  const line = (corners, kind) => {
    const drawn = document.createElementNS(SVG, "polyline");
    drawn.setAttribute("points", corners.map(turn).map(point => point.join()).join(" "));
    drawn.setAttribute("class", `line ${kind}`);
    drawing.append(drawn);
  };
  // The strongest lines are drawn last, so that they stay whole where lines cross.
  for (const kind of ["row", "condition", "value"]) {
    for (const leg of route.legs.filter(leg => leg.kind === kind)) {
      const others = [...shape.at].filter(([id]) => id !== leg.from && id !== leg.to).map(([, point]) => turn(point));
      line(bend(turn(shape.at.get(leg.from)), turn(shape.at.get(leg.to)), others, shape.gap), kind);
    }
  }
  for (const stop of route.stops.filter(stop => unread(route, stop))) {
    const [along, side] = turn(shape.at.get(stop.id));
    line([[along - (shape.across ? 52 : 28), side], [along, side]], "unread");
  }
  const map = element("div", { class: `map ${shape.across ? "across" : "down"}` }, drawing,
    ...readingOrder(route).map(id => button(route, stops.get(id), shape, pick)));
  map.style.height = `${shape.height}px`;
  if (shape.across) map.style.width = `${shape.width}px`;
  return map;
}

function button(route, stop, shape, pick) {
  const [x, y] = shape.at.get(stop.id);
  const asked = stop.id === route.asked;
  const name = stop.plain ? [stop.plain.name] : breakable(stop.name);
  const made = element("button", {
    type: "button", class: `stop${asked ? " asked" : ""}`, "data-id": stop.id, onclick: () => pick(stop.id),
  }, element("span", { class: "ring" }), element("span", { class: "name" }, ...name));
  made.style.left = `${x}px`;
  made.style.top = `${y}px`;
  if (shape.across) made.style.setProperty("--room", `${asked ? Math.max(shape.room, shape.last - 8) : shape.room}px`);
  else made.style.setProperty("--label", `${shape.label - x}px`);
  return made;
}
