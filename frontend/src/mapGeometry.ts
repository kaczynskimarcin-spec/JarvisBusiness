export type MapRect = { x: number; y: number; width: number; height: number };
type Point = { x: number; y: number };
const center = (r: MapRect): Point => ({ x: r.x + r.width / 2, y: r.y + r.height / 2 });
const same = (a: Point, b: Point) => Math.abs(a.x - b.x) < .01 && Math.abs(a.y - b.y) < .01;
const inside = (p: Point, r: MapRect) => p.x > r.x + .01 && p.x < r.x + r.width - .01 && p.y > r.y + .01 && p.y < r.y + r.height - .01;

function clear(a: Point, b: Point, obstacles: MapRect[]) {
  return !obstacles.some(r => a.x === b.x
    ? a.x > r.x + .01 && a.x < r.x + r.width - .01 && Math.max(a.y, b.y) > r.y + .01 && Math.min(a.y, b.y) < r.y + r.height - .01
    : a.y > r.y + .01 && a.y < r.y + r.height - .01 && Math.max(a.x, b.x) > r.x + .01 && Math.min(a.x, b.x) < r.x + r.width - .01);
}

function port(rect: MapRect, toward: Point, shift: number) {
  const c = center(rect), dx = toward.x - c.x, dy = toward.y - c.y;
  if (Math.abs(dx) / rect.width >= Math.abs(dy) / rect.height) {
    const side = dx >= 0 ? 1 : -1;
    return [{ x: c.x + side * (rect.width / 2 + 2), y: c.y + shift }, { x: c.x + side * (rect.width / 2 + 8), y: c.y + shift }];
  }
  const side = dy >= 0 ? 1 : -1;
  return [{ x: c.x, y: c.y + side * (rect.height / 2 + 2) }, { x: c.x, y: c.y + side * (rect.height / 2 + 8) }];
}

function rounded(points: Point[]) {
  const reduced = points.filter((p, i) => !i || !same(p, points[i - 1])).filter((p, i, all) => !i || i === all.length - 1 || !((all[i - 1].x === p.x && p.x === all[i + 1].x) || (all[i - 1].y === p.y && p.y === all[i + 1].y)));
  if (!reduced.length) return "";
  let d = `M${reduced[0].x} ${reduced[0].y}`;
  for (let i = 1; i < reduced.length - 1; i++) {
    const a = reduced[i - 1], b = reduced[i], c = reduced[i + 1];
    const radius = Math.min(20, Math.hypot(b.x - a.x, b.y - a.y) / 2, Math.hypot(c.x - b.x, c.y - b.y) / 2);
    const approach = { x: b.x + Math.sign(a.x - b.x) * radius, y: b.y + Math.sign(a.y - b.y) * radius };
    const leave = { x: b.x + Math.sign(c.x - b.x) * radius, y: b.y + Math.sign(c.y - b.y) * radius };
    d += ` L${approach.x} ${approach.y} Q${b.x} ${b.y} ${leave.x} ${leave.y}`;
  }
  return d + ` L${reduced.at(-1)!.x} ${reduced.at(-1)!.y}`;
}

/** Route measured card edges through free gutters; never draw through another card. */
export function connectionPath(from: string, to: string, cards: Record<string, MapRect>, core?: MapRect, lane = 0) {
  const source = cards[from], target = cards[to];
  if (!source || !target) return "";
  if (from === to) {
    const side = center(source).x <= 500 ? 1 : -1;
    const x = center(source).x + side * (source.width / 2 + 2), y = center(source).y;
    return `M${x} ${y - source.height * .22} C${x + side * 26} ${y - source.height * .22} ${x + side * 26} ${y + source.height * .22} ${x} ${y + source.height * .22}`;
  }
  const [a, start] = port(source, center(target), lane), [b, end] = port(target, center(source), lane);
  const obstacles = [...Object.values(cards), ...(core ? [core] : [])].map(r => ({ x: r.x - 6, y: r.y - 6, width: r.width + 12, height: r.height + 12 }));
  const coordinates = (values: number[], max: number) => [...new Set(values.filter(v => v >= 4 && v <= max - 4))].sort((a, b) => a - b);
  const xs = coordinates([4, 996, start.x, end.x, ...obstacles.flatMap(r => [r.x - 2, r.x + r.width + 2])], 1000);
  const ys = coordinates([4, 496, start.y, end.y, ...obstacles.flatMap(r => [r.y - 2, r.y + r.height + 2])], 500);
  const sx = xs.indexOf(start.x), sy = ys.indexOf(start.y), ex = xs.indexOf(end.x), ey = ys.indexOf(end.y);
  if ([sx, sy, ex, ey].some(v => v < 0)) return "";
  const key = (x: number, y: number) => y * xs.length + x;
  const origin = key(sx, sy), goal = key(ex, ey);
  const score = new Map<number, number>([[origin, 0]]), previous = new Map<number, number>();
  const point = (id: number) => ({ x: xs[id % xs.length], y: ys[Math.floor(id / xs.length)] });
  const priority = (id: number) => score.get(id)! + Math.abs(point(id).x - end.x) + Math.abs(point(id).y - end.y);
  const open = new Set([origin]), closed = new Set<number>();
  while (open.size) {
    let current = -1, best = Infinity;
    for (const id of open) { const value = priority(id); if (value < best) { best = value; current = id; } }
    if (current === goal) {
      const route = [point(current)];
      while (previous.has(current)) { current = previous.get(current)!; route.unshift(point(current)); }
      return rounded([a, ...route, b]);
    }
    open.delete(current); closed.add(current);
    const x = current % xs.length, y = Math.floor(current / xs.length), p = point(current);
    for (const [nx, ny] of [[x - 1, y], [x + 1, y], [x, y - 1], [x, y + 1]]) {
      if (nx < 0 || ny < 0 || nx >= xs.length || ny >= ys.length) continue;
      const next = key(nx, ny), q = point(next);
      if (closed.has(next) || obstacles.some(r => inside(q, r)) || !clear(p, q, obstacles)) continue;
      const parent = previous.get(current), prev = parent === undefined ? p : point(parent);
      const bend = (prev.x === p.x) !== (p.x === q.x) ? 9 : 0;
      const cost = score.get(current)! + Math.abs(p.x - q.x) + Math.abs(p.y - q.y) + bend;
      if (cost < (score.get(next) ?? Infinity)) { score.set(next, cost); previous.set(next, current); open.add(next); }
    }
  }
  // No free corridor: hide the guide instead of suggesting a line through a card.
  return "";
}
