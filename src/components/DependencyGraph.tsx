import { useMemo, useState } from 'react';
import type { DependencyGraphData, GraphEdge } from '../types/project';

const NODE_W = 190;
const NODE_H = 30;
const GAP_X = 70;
const GAP_Y = 14;
const MAX_NODES = 250;

interface Placed {
  id: string;
  label: string;
  kind: 'module' | 'stdlib' | 'external' | 'unresolved';
  x: number;
  y: number;
  inCycle: boolean;
  entry: boolean;
  unused: boolean;
}

function shorten(text: string): string {
  return text.length > 27 ? `…${text.slice(-26)}` : text;
}

/** Columns follow the dependency depth: what a module needs is on its right. */
function layout(graph: DependencyGraphData): { nodes: Placed[]; width: number; height: number } {
  const modules = graph.nodes.filter((n) => n.kind === 'module');
  const depth = new Map<string, number>(modules.map((n) => [n.id, 0]));
  const cycleOf = new Map<string, string[]>();
  for (const cycle of graph.cycles) for (const id of cycle) cycleOf.set(id, cycle);
  const outgoing = new Map<string, string[]>();
  for (const edge of graph.edges) {
    if (edge.kind === 'internal') outgoing.set(edge.source, [...(outgoing.get(edge.source) ?? []), edge.target]);
  }
  // `order` lists dependencies first, so its reverse visits importers first.
  // Members of a cycle are contiguous and share one column.
  const reversed = [...graph.order].reverse();
  for (let i = 0; i < reversed.length; ) {
    const group = cycleOf.get(reversed[i]) ?? [reversed[i]];
    const level = Math.max(...group.map((id) => depth.get(id) ?? 0));
    for (const id of group) depth.set(id, level);
    for (const id of group) {
      for (const target of outgoing.get(id) ?? []) {
        if (!group.includes(target)) depth.set(target, Math.max(depth.get(target) ?? 0, level + 1));
      }
    }
    i += group.length;
  }
  const last = Math.max(0, ...depth.values()) + 1;
  const columns = new Map<number, Array<Omit<Placed, 'x' | 'y'>>>();
  const put = (column: number, node: Omit<Placed, 'x' | 'y'>) =>
    columns.set(column, [...(columns.get(column) ?? []), node]);
  for (const n of modules) {
    put(depth.get(n.id) ?? 0, {
      id: n.id,
      label: shorten(n.id),
      kind: 'module',
      inCycle: Boolean(n.in_cycle),
      entry: Boolean(n.entry_point),
      unused: Boolean(n.unused),
    });
  }
  const leaf = { inCycle: false, entry: false, unused: false };
  for (const n of graph.nodes) {
    if (n.kind !== 'module') put(last, { id: `ext:${n.id}`, label: shorten(n.id), kind: n.kind, ...leaf });
  }
  for (const target of new Set(graph.unresolved.map((e) => e.target))) {
    put(last, { id: `missing:${target}`, label: shorten(target), kind: 'unresolved', ...leaf });
  }
  const nodes: Placed[] = [];
  let rows = 0;
  const keys = [...columns.keys()].sort((a, b) => a - b);
  keys.forEach((key, column) => {
    const items = columns.get(key) ?? [];
    rows = Math.max(rows, items.length);
    items.forEach((node, row) => {
      nodes.push({ ...node, x: 10 + column * (NODE_W + GAP_X), y: 10 + row * (NODE_H + GAP_Y) });
    });
  });
  return { nodes, width: 10 + keys.length * (NODE_W + GAP_X), height: 20 + rows * (NODE_H + GAP_Y) };
}

const edgeTarget = (edge: GraphEdge): string =>
  edge.kind === 'internal' ? edge.target : `${edge.kind === 'unresolved' ? 'missing' : 'ext'}:${edge.target}`;

const NODE_STYLE: Record<Placed['kind'], string> = {
  module: 'fill-white dark:fill-slate-950 stroke-slate-400 dark:stroke-slate-600',
  stdlib: 'fill-slate-100 dark:fill-slate-800 stroke-slate-300 dark:stroke-slate-700',
  external: 'fill-amber-50 dark:fill-amber-950 stroke-amber-500',
  unresolved: 'fill-red-50 dark:fill-red-950 stroke-red-500',
};

export function DependencyGraph({ graph }: { graph: DependencyGraphData }) {
  const [selected, setSelected] = useState<string | null>(null);
  const { nodes, width, height } = useMemo(() => layout(graph), [graph]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  if (nodes.length > MAX_NODES) {
    return (
      <p className="p-4 text-sm text-slate-600 dark:text-slate-400">
        Le graphe contient {nodes.length} nœuds, trop pour un schéma lisible. Consultez la liste des imports ci-dessous.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <div className="max-h-[560px] overflow-auto rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900">
        <svg width={width} height={height} role="group" aria-label="Graphe des dépendances entre modules">
          <defs>
            <marker id="arrow" viewBox="0 0 8 8" refX="8" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 0L8 4L0 8z" className="fill-slate-400" />
            </marker>
          </defs>
          {graph.edges.map((edge, index) => {
            const from = byId.get(edge.source);
            const to = byId.get(edgeTarget(edge));
            if (!from || !to) return null;
            const cyclic = from.inCycle && to.inCycle && from.x === to.x;
            const active = selected === null || selected === from.id || selected === to.id;
            const y1 = from.y + NODE_H / 2;
            const y2 = to.y + NODE_H / 2;
            const x1 = from.x + NODE_W;
            const path = cyclic
              ? `M${x1} ${y1} C${x1 + 45} ${y1}, ${x1 + 45} ${y2}, ${x1} ${y2}`
              : `M${x1} ${y1} C${x1 + 35} ${y1}, ${to.x - 35} ${y2}, ${to.x} ${y2}`;
            return (
              <path
                key={`${edge.source}-${edge.target}-${index}`}
                d={path}
                fill="none"
                markerEnd="url(#arrow)"
                strokeWidth={selected && active ? 2 : 1.2}
                strokeDasharray={edge.kind === 'internal' ? undefined : '4 3'}
                opacity={active ? 1 : 0.15}
                className={cyclic || edge.kind === 'unresolved' ? 'stroke-red-500' : 'stroke-slate-400'}
              />
            );
          })}
          {nodes.map((node) => (
            <g
              key={node.id}
              role="button"
              tabIndex={0}
              aria-pressed={selected === node.id}
              aria-label={node.id.replace(/^(ext|missing):/, '')}
              className="cursor-pointer"
              onClick={() => setSelected(selected === node.id ? null : node.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  setSelected(selected === node.id ? null : node.id);
                }
              }}
            >
              <title>{node.id.replace(/^(ext|missing):/, '')}</title>
              <rect
                x={node.x}
                y={node.y}
                width={NODE_W}
                height={NODE_H}
                rx={6}
                strokeWidth={selected === node.id ? 2.5 : node.entry ? 2 : 1}
                strokeDasharray={node.unused ? '4 3' : undefined}
                className={
                  node.inCycle
                    ? 'fill-red-50 dark:fill-red-950 stroke-red-500'
                    : node.entry
                      ? 'fill-blue-50 dark:fill-blue-950 stroke-blue-600'
                      : NODE_STYLE[node.kind]
                }
              />
              <text
                x={node.x + 10}
                y={node.y + NODE_H / 2 + 4}
                className="fill-slate-800 dark:fill-slate-200 font-mono text-[11px]"
              >
                {node.label}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-600 dark:text-slate-400">
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border-2 border-blue-600" />Point d’entrée</li>
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border-2 border-red-500" />Cycle ou fichier introuvable</li>
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border border-amber-500" />Dépendance externe</li>
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border border-dashed border-slate-500" />Module inutilisé</li>
        <li>Un module pointe vers ce qu’il importe. Sélectionnez un nœud pour isoler ses liens.</li>
      </ul>
    </div>
  );
}
