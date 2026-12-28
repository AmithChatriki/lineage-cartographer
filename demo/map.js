// Works out where the stops and lines of a route go. It draws nothing, so it can be tested without a page.

const STRENGTH = { row: 0, condition: 1, value: 2 };

/** Stops in the order a reader should meet them, each after every stop that leads to it. */
export function readingOrder(route) {
  const { before, after } = neighbours(route);
  const steps = longest(before);
  const unread = startsUnread(route, before);
  const order = [];
  const visit = id => {
    if (order.includes(id)) return;
    [...before.get(id)].sort((a, b) => steps.get(b) - steps.get(a) || unread(a) - unread(b)).forEach(visit);
    order.push(id);
  };
  if (route.direction === "back") visit(route.asked);
  [...after.keys()].sort((a, b) => steps.get(a) - steps.get(b)).forEach(visit);
  return order;
}

/** A column and a lane for each stop. On the way back to the start, a shorter line is spread over the full length. */
export function place(route) {
  const { before, after } = neighbours(route);
  const steps = longest(before), left = longest(after);
  const length = Math.max(1, ...steps.values());
  const at = id => {
    if (route.direction === "on") return steps.get(id);
    const whole = steps.get(id) + left.get(id);
    return whole ? (steps.get(id) / whole) * length : 0;
  };
  const columns = new Map([...before.keys()].map(id => [id, at(id)]));
  const lanes = new Map();
  const taken = [];
  for (const line of linesOf(route, before, after, columns)) {
    const from = columns.get(line[0]), to = columns.get(line.at(-1));
    // The longest line lies in the middle, and side lines go below and above it in turn.
    let tries = 0, lane;
    const full = () => taken.some(([on, a, b]) => on === lane && from < b + 0.9 && to > a - 0.9);
    do {
      lane = tries % 2 ? (tries + 1) / 2 : -tries / 2;
      tries++;
    } while (full());
    taken.push([lane, from, to]);
    line.forEach(id => lanes.set(id, lane));
  }
  const top = Math.min(...lanes.values());
  lanes.forEach((lane, id) => lanes.set(id, lane - top));
  const height = Math.max(...lanes.values()) + 1;
  // Where several lines end together, the last stop sits between them.
  const feeders = [...before.get(route.asked)].map(id => lanes.get(id));
  if (route.direction === "back" && new Set(feeders).size > 1) {
    lanes.set(route.asked, (Math.min(...feeders) + Math.max(...feeders)) / 2);
  }
  return { columns, lanes, length, height };
}

/** Tells whether everything before a stop starts at tables that the tracer could not read. */
function startsUnread(route, before) {
  const gaps = new Set(route.stops.filter(stop => stop.gaps?.length).map(stop => stop.id));
  const check = id => before.get(id).size ? [...before.get(id)].every(check) : gaps.has(id);
  return check;
}

function neighbours(route) {
  const before = new Map(route.stops.map(stop => [stop.id, new Set()]));
  const after = new Map(route.stops.map(stop => [stop.id, new Set()]));
  for (const leg of route.legs) {
    before.get(leg.to).add(leg.from);
    after.get(leg.from).add(leg.to);
  }
  return { before, after };
}

/** The longest way to each stop, counted in legs. */
function longest(links) {
  const found = new Map();
  const count = id => {
    if (!found.has(id)) {
      found.set(id, 0);
      found.set(id, Math.max(0, ...[...links.get(id)].map(next => count(next) + 1)));
    }
    return found.get(id);
  };
  [...links.keys()].forEach(count);
  return found;
}

/** Splits the route into lines, the longest first, each stop on one line only. */
function linesOf(route, before, after, columns) {
  const unread = startsUnread(route, before);
  const kinds = new Map(route.legs.map(leg => [`${leg.from}>${leg.to}`, STRENGTH[leg.kind]]));
  const free = new Set(before.keys());
  const lines = [];
  while (free.size) {
    const best = new Map();
    const through = id => {
      if (!best.has(id)) {
        const next = [...after.get(id)].filter(to => free.has(to))
          .map(to => ({ line: through(to), kind: kinds.get(`${id}>${to}`) }))
          .sort((a, b) => b.line.length - a.line.length || b.kind - a.kind)[0];
        best.set(id, [id, ...(next?.line ?? [])]);
      }
      return best.get(id);
    };
    const line = [...free].map(through)
      .sort((a, b) => b.length - a.length || unread(a[0]) - unread(b[0]) || columns.get(a[0]) - columns.get(b[0]))[0];
    line.forEach(id => free.delete(id));
    lines.push(line);
  }
  return lines;
}

/** The corners of the line between two points, running along `main` and changing lane at 45 degrees. */
export function bend(from, to, others, gap) {
  const [x1, y1] = from, [x2, y2] = to;
  const slope = Math.min(Math.abs(y2 - y1), x2 - x1);
  const options = y1 === y2
    ? [[from, to], ...[1, -1].map(side => detour(from, to, side * gap))]
    : [
      [from, [x2 - slope, y1], to],
      [from, [x1 + slope, y2], to],
      ...[gap, -gap].map(shift => {
        const middle = y1 + shift, a = Math.abs(shift), b = Math.abs(y2 - middle);
        return [from, [x1 + a, middle], [Math.max(x1 + a, x2 - b), middle], to];
      }),
    ];
  const hits = corners => others.filter(point => touches(corners, point, gap * 0.4)).length;
  return options.reduce((best, option) => hits(option) < hits(best) ? option : best);
}

function detour([x1, y], [x2], shift) {
  const run = Math.min(Math.abs(shift), (x2 - x1) / 2);
  return [[x1, y], [x1 + run, y + shift], [x2 - run, y + shift], [x2, y]];
}

function touches(corners, [x, y], near) {
  return corners.slice(1).some(([x2, y2], i) => {
    const [x1, y1] = corners[i];
    const long = (x2 - x1) ** 2 + (y2 - y1) ** 2;
    const along = long ? Math.max(0, Math.min(1, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / long)) : 0;
    return Math.hypot(x1 + along * (x2 - x1) - x, y1 + along * (y2 - y1) - y) < near;
  });
}
