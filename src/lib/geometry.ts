/** Geometry of the native SVG charts: pure functions, tested without a browser. */

export interface Point {
  x: number;
  y: number;
}

/** Nodes evenly spread on a circle, the first one at the top, clockwise. */
export function circleLayout(ids: string[], center: Point, radius: number): Map<string, Point & { angle: number }> {
  const placed = new Map<string, Point & { angle: number }>();
  ids.forEach((id, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(1, ids.length);
    placed.set(id, { x: center.x + radius * Math.cos(angle), y: center.y + radius * Math.sin(angle), angle });
  });
  return placed;
}

/**
 * A curved, directed link between two nodes: bent toward the center, and to one side according to
 * its direction, so that A → B and B → A never overlap. Ends stop at `gap` from the node centres.
 */
export function curvedLink(from: Point, to: Point, center: Point, gap: number, side: 1 | -1): string {
  const mid = { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 };
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy) || 1;
  const normal = { x: -dy / length, y: dx / length };
  const control = {
    x: center.x + (mid.x - center.x) * 0.35 + normal.x * 22 * side,
    y: center.y + (mid.y - center.y) * 0.35 + normal.y * 22 * side,
  };
  const start = toward(from, control, gap);
  const end = toward(to, control, gap + 2);
  return `M${r(start.x)} ${r(start.y)} Q${r(control.x)} ${r(control.y)} ${r(end.x)} ${r(end.y)}`;
}

function toward(p: Point, q: Point, distance: number): Point {
  const dx = q.x - p.x;
  const dy = q.y - p.y;
  const length = Math.hypot(dx, dy) || 1;
  return { x: p.x + (dx / length) * distance, y: p.y + (dy / length) * distance };
}

const r = (n: number) => Math.round(n * 10) / 10;

export interface Arc {
  id: string;
  value: number;
  path: string;
  /** Middle angle, for a label. */
  angle: number;
}

/** Ring segments (donut) for positive values; a single value draws a full ring in two halves. */
export function ringArcs(values: Array<{ id: string; value: number }>, center: Point, outer: number, inner: number, padding = 0.012): Arc[] {
  const total = values.reduce((n, v) => n + Math.max(0, v.value), 0);
  if (total <= 0) return [];
  const arcs: Arc[] = [];
  let start = -Math.PI / 2;
  for (const { id, value } of values) {
    if (value <= 0) continue;
    const sweep = (2 * Math.PI * value) / total;
    const pad = values.length > 1 ? Math.min(padding, sweep / 4) : 0;
    const a0 = start + pad;
    const a1 = start + sweep - pad;
    arcs.push({ id, value, angle: (a0 + a1) / 2, path: annularSector(center, outer, inner, a0, a1) });
    start += sweep;
  }
  return arcs;
}

function annularSector(c: Point, outer: number, inner: number, a0: number, a1: number): string {
  // A full turn cannot be one arc: split it.
  if (a1 - a0 >= 2 * Math.PI - 1e-6) {
    const mid = a0 + Math.PI;
    return `${annularSector(c, outer, inner, a0, mid)} ${annularSector(c, outer, inner, mid, a1)}`;
  }
  const large = a1 - a0 > Math.PI ? 1 : 0;
  const p = (radius: number, a: number) => `${r(c.x + radius * Math.cos(a))} ${r(c.y + radius * Math.sin(a))}`;
  return [
    `M${p(outer, a0)}`,
    `A${outer} ${outer} 0 ${large} 1 ${p(outer, a1)}`,
    `L${p(inner, a1)}`,
    `A${inner} ${inner} 0 ${large} 0 ${p(inner, a0)}`,
    'Z',
  ].join(' ');
}
