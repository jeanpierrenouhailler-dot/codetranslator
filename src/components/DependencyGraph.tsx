import { useEffect, useMemo, useRef, useState } from 'react';
import { Maximize2, Minus, Plus } from 'lucide-react';
import { markMilestone } from '../lib/progress';
import type { AnalyzedFile, DependencyGraphData, GraphEdge, TranslatedFile } from '../types/project';
import { ProjectFileInsight } from './ProjectFileInsight';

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
  module: 'fill-surface stroke-slate-400 dark:stroke-slate-500',
  stdlib: 'fill-raised stroke-slate-300 dark:stroke-slate-600',
  external: 'fill-amber-50 dark:fill-amber-950 stroke-amber-500',
  unresolved: 'fill-red-50 dark:fill-red-950 stroke-red-500',
};

interface View {
  x: number;
  y: number;
  w: number;
  h: number;
}

const ZOOM_STEP = 1.25;
const clean = (id: string) => id.replace(/^(ext|missing):/, '');

/**
 * The project's imports as a graph: what a module needs is on its right. Zoom with the buttons,
 * Ctrl + molette or + / − ; move by dragging the background or with the arrow keys; select a module
 * to see what it imports and who imports it. Import cycles are drawn in red and listed.
 */
export function DependencyGraph({
  graph,
  files,
  translated,
  languages,
}: {
  graph: DependencyGraphData;
  /** Optional (Phase UI 2): analysis and translation of the files, for the details of a selected module. */
  files?: AnalyzedFile[];
  translated?: TranslatedFile[];
  languages?: { source: string; target: string };
}) {
  const [selected, setSelectedState] = useState<string | null>(null);
  const setSelected = (id: string | null) => {
    setSelectedState(id);
    if (id) markMilestone('graph_explored');
  };
  const [highlight, setHighlight] = useState<string[] | null>(null);
  const { nodes, width, height } = useMemo(() => layout(graph), [graph]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const full: View = useMemo(() => ({ x: 0, y: 0, w: Math.max(width, 200), h: Math.max(height, 120) }), [width, height]);
  const [view, setView] = useState<View>(full);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const drag = useRef<{ x: number; y: number; view: View } | null>(null);
  const box = useRef<HTMLDivElement>(null);

  // Real size (1 unit = 1 pixel) at first, from the top left: the labels stay readable.
  const actual = (s: { w: number; h: number }): View => ({ x: 0, y: 0, w: s.w, h: s.h });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setSize({ w: el.clientWidth || 600, h: el.clientHeight || 480 });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (size) setView(full.w <= size.w && full.h <= size.h ? full : actual(size));
    // A resize keeps the current view; a new graph starts again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [full, size === null]);

  const zoom = (factor: number) =>
    setView((v) => {
      const w = Math.min(full.w * 4, Math.max(80, v.w / factor));
      const h = (w / v.w) * v.h;
      return { x: v.x + (v.w - w) / 2, y: v.y + (v.h - h) / 2, w, h };
    });
  const pan = (dx: number, dy: number) => setView((v) => ({ ...v, x: v.x + dx * v.w, y: v.y + dy * v.h }));

  // Ctrl + wheel zooms; a plain wheel keeps scrolling the page.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoom(e.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  });

  if (nodes.length > MAX_NODES) {
    return (
      <p className="p-4 text-sm text-muted">
        Le graphe contient {nodes.length} nœuds, trop pour un schéma lisible. Consultez la liste des imports ci-dessous.
      </p>
    );
  }

  const focus = selected ? [selected] : highlight;
  const edgeLit = (from: string, to: string) => {
    if (!focus) return true;
    if (highlight && !selected) return highlight.includes(from) && highlight.includes(clean(to));
    return focus.includes(from) || focus.includes(to);
  };
  const imports = selected ? graph.edges.filter((e) => e.source === selected) : [];
  const importers = selected ? graph.edges.filter((e) => e.kind === 'internal' && e.target === clean(selected)) : [];
  const percent = size ? Math.round(Math.min(size.w / view.w, size.h / view.h) * 100) : 100;
  const toolButton = 'grid h-8 w-8 place-items-center rounded-lg border border-line bg-surface text-ink hover:bg-raised';

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1" role="toolbar" aria-label="Zoom du graphe">
          <button type="button" onClick={() => zoom(ZOOM_STEP)} className={toolButton} aria-label="Zoomer">
            <Plus className="h-4 w-4" aria-hidden="true" />
          </button>
          <button type="button" onClick={() => zoom(1 / ZOOM_STEP)} className={toolButton} aria-label="Dézoomer">
            <Minus className="h-4 w-4" aria-hidden="true" />
          </button>
          <button type="button" onClick={() => setView(full)} className={toolButton} aria-label="Tout afficher">
            <Maximize2 className="h-4 w-4" aria-hidden="true" />
          </button>
          {size && (
            <button type="button" onClick={() => setView(actual(size))} className={`${toolButton} w-auto px-2 text-xs`}>
              Taille réelle
            </button>
          )}
          <span className="ml-2 text-xs tabular-nums text-muted" aria-live="polite">{percent} %</span>
        </div>
        <p className="text-xs text-muted">Glisser pour déplacer · Ctrl + molette pour zoomer · flèches au clavier</p>
      </div>
      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_16rem]">
        <div
          ref={box}
          tabIndex={0}
          aria-label="Graphe des dépendances : flèches pour déplacer, + et − pour zoomer, 0 pour tout afficher"
          onKeyDown={(e) => {
            const moves: Record<string, [number, number]> = { ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] };
            if (e.target !== e.currentTarget) return;
            if (moves[e.key]) pan(...moves[e.key]);
            else if (e.key === '+' || e.key === '=') zoom(ZOOM_STEP);
            else if (e.key === '-') zoom(1 / ZOOM_STEP);
            else if (e.key === '0') setView(full);
            else if (e.key === 'Escape') {
              setSelected(null);
              setHighlight(null);
            } else return;
            e.preventDefault();
          }}
          className="h-[480px] touch-none overflow-hidden rounded-xl border border-line bg-raised/50"
        >
          <svg
            viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
            preserveAspectRatio="xMinYMin meet"
            className={`h-full w-full ${drag.current ? 'cursor-grabbing' : 'cursor-grab'}`}
            role="group"
            aria-label="Graphe des dépendances entre modules"
            onPointerDown={(e) => {
              if ((e.target as Element).closest('[data-node]')) return;
              (e.currentTarget as Element).setPointerCapture(e.pointerId);
              drag.current = { x: e.clientX, y: e.clientY, view };
            }}
            onPointerMove={(e) => {
              const d = drag.current;
              if (!d) return;
              const rect = (e.currentTarget as Element).getBoundingClientRect();
              const scale = Math.max(d.view.w / rect.width, d.view.h / rect.height);
              setView({ ...d.view, x: d.view.x - (e.clientX - d.x) * scale, y: d.view.y - (e.clientY - d.y) * scale });
            }}
            onPointerUp={() => {
              drag.current = null;
            }}
            onPointerCancel={() => {
              drag.current = null;
            }}
          >
            <defs>
              <marker id="arrow" viewBox="0 0 8 8" refX="8" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0 0L8 4L0 8z" className="fill-slate-400" />
              </marker>
              <marker id="arrow-red" viewBox="0 0 8 8" refX="8" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0 0L8 4L0 8z" className="fill-red-500" />
              </marker>
            </defs>
            {graph.edges.map((edge, index) => {
              const from = byId.get(edge.source);
              const to = byId.get(edgeTarget(edge));
              if (!from || !to) return null;
              const cyclic = from.inCycle && to.inCycle && from.x === to.x;
              const active = edgeLit(from.id, to.id);
              const y1 = from.y + NODE_H / 2;
              const y2 = to.y + NODE_H / 2;
              const x1 = from.x + NODE_W;
              const path = cyclic
                ? `M${x1} ${y1} C${x1 + 45} ${y1}, ${x1 + 45} ${y2}, ${x1} ${y2}`
                : `M${x1} ${y1} C${x1 + 35} ${y1}, ${to.x - 35} ${y2}, ${to.x} ${y2}`;
              const red = cyclic || edge.kind === 'unresolved';
              return (
                <path
                  key={`${edge.source}-${edge.target}-${index}`}
                  d={path}
                  fill="none"
                  markerEnd={red ? 'url(#arrow-red)' : 'url(#arrow)'}
                  strokeWidth={focus && active ? 2.2 : 1.2}
                  strokeDasharray={edge.kind === 'internal' ? undefined : '4 3'}
                  opacity={active ? 1 : 0.12}
                  className={red ? 'stroke-red-500' : 'stroke-slate-400'}
                />
              );
            })}
            {nodes.map((node) => {
              const dim = focus !== null && !focus.includes(node.id) && !(selected && (imports.some((e) => edgeTarget(e) === node.id) || importers.some((e) => e.source === node.id)));
              return (
                <g
                  key={node.id}
                  data-node
                  role="button"
                  tabIndex={0}
                  aria-pressed={selected === node.id}
                  aria-label={`${clean(node.id)}${node.inCycle ? ', dans un cycle' : ''}${node.entry ? ', point d’entrée' : ''}${node.unused ? ', inutilisé' : ''}`}
                  className="cursor-pointer"
                  opacity={dim ? 0.35 : 1}
                  onClick={() => {
                    setHighlight(null);
                    setSelected(selected === node.id ? null : node.id);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setHighlight(null);
                      setSelected(selected === node.id ? null : node.id);
                    }
                  }}
                >
                  <title>{clean(node.id)}</title>
                  <rect
                    x={node.x}
                    y={node.y}
                    width={NODE_W}
                    height={NODE_H}
                    rx={8}
                    strokeWidth={selected === node.id ? 2.5 : node.entry ? 2 : 1}
                    strokeDasharray={node.unused ? '4 3' : undefined}
                    className={
                      node.inCycle
                        ? 'fill-red-50 dark:fill-red-950 stroke-red-500'
                        : node.entry
                          ? 'fill-indigo-50 dark:fill-indigo-950 stroke-indigo-500'
                          : NODE_STYLE[node.kind]
                    }
                  />
                  {node.inCycle && (
                    <text x={node.x + NODE_W - 16} y={node.y + NODE_H / 2 + 4} className="fill-red-600 dark:fill-red-400 text-[12px] font-bold" aria-hidden="true">
                      ↻
                    </text>
                  )}
                  <text x={node.x + 10} y={node.y + NODE_H / 2 + 4} className="fill-ink font-mono text-[11px]">
                    {node.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
        <aside className="space-y-3 rounded-xl border border-line bg-surface p-3 text-xs" aria-live="polite" aria-label="Détail de la sélection">
          {selected ? (
            <>
              {byId.get(selected)?.kind === 'module' ? (
                <ProjectFileInsight graph={graph} id={selected} files={files} translated={translated} languages={languages} onSelect={(id) => setSelected(id)} />
              ) : (
                <>
                  <p className="break-all font-mono text-sm font-semibold text-ink">{clean(selected)}</p>
                  <p className="text-muted">
                    {byId.get(selected)?.kind === 'unresolved' ? 'Import introuvable dans le projet.' : byId.get(selected)?.kind === 'stdlib' ? 'Bibliothèque standard.' : 'Paquet externe.'}
                  </p>
                  <div>
                    <p className="font-semibold text-ink">Importé par ({graph.edges.filter((e) => edgeTarget(e) === selected).length})</p>
                    <ul className="mt-1 space-y-0.5">
                      {graph.edges
                        .filter((e) => edgeTarget(e) === selected)
                        .map((e, i) => (
                          <li key={i}>
                            <button type="button" onClick={() => setSelected(e.source)} className="break-all text-left font-mono text-muted hover:text-accent">
                              {e.source}
                            </button>
                          </li>
                        ))}
                    </ul>
                  </div>
                </>
              )}
              <button type="button" onClick={() => setSelected(null)} className="font-medium text-accent hover:underline">
                Désélectionner
              </button>
            </>
          ) : (
            <p className="text-muted">Sélectionnez un module (clic, ou Tab puis Entrée) pour voir ce qu’il importe et qui l’importe.</p>
          )}
          {graph.cycles.length > 0 && (
            <div className="border-t border-line pt-3">
              <p className="font-semibold text-danger">↻ {graph.cycles.length} cycle{graph.cycles.length > 1 ? 's' : ''} d’imports</p>
              <ul className="mt-1 space-y-1">
                {graph.cycles.map((cycle, i) => (
                  <li key={i}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelected(null);
                        setHighlight(highlight === cycle ? null : cycle);
                      }}
                      aria-pressed={highlight === cycle}
                      className="break-all text-left font-mono text-muted hover:text-ink"
                    >
                      {cycle.join(' → ')} → {cycle[0]}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
      </div>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border-2 border-indigo-500" />Point d’entrée</li>
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border-2 border-red-500" />↻ Cycle, ou fichier introuvable</li>
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border border-amber-500" />Dépendance externe</li>
        <li><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm border border-dashed border-slate-500" />Module inutilisé</li>
        <li>Un module pointe vers ce qu’il importe.</li>
      </ul>
    </div>
  );
}
