/**
 * Exploring a project from its import graph only (`/projects/:id/overview`). "Impact" here means the files
 * that import a file, directly or through others: files that may be concerned by a change. It says nothing
 * about behaviour, and a file whose imports could not all be resolved is shown as an unknown relation.
 */
import type { AnalyzedFile, DependencyGraphData, GraphEdge, TranslatedFile } from '../types/project';

export interface Reached {
  id: string;
  depth: number;
  /** The file through which it is reached (the previous step), null at depth 1. */
  via: string | null;
}

export interface Impact {
  /** Files that import this file. */
  direct: string[];
  /** Files that import it through other files. */
  indirect: Reached[];
  /** Files with an import the engine could not resolve: they may import this file, or not. */
  unknown: string[];
}

export interface Needs {
  direct: string[];
  indirect: Reached[];
  external: GraphEdge[];
  unresolved: GraphEdge[];
}

function internal(graph: DependencyGraphData): GraphEdge[] {
  return graph.edges.filter((e) => e.kind === 'internal');
}

function walk(start: string, next: Map<string, string[]>): Reached[] {
  const seen = new Map<string, Reached>([[start, { id: start, depth: 0, via: null }]]);
  const queue = [start];
  while (queue.length) {
    const current = queue.shift()!;
    const depth = seen.get(current)!.depth;
    for (const other of next.get(current) ?? []) {
      if (seen.has(other)) continue;
      seen.set(other, { id: other, depth: depth + 1, via: depth === 0 ? null : current });
      queue.push(other);
    }
  }
  seen.delete(start);
  return [...seen.values()].sort((a, b) => a.depth - b.depth || a.id.localeCompare(b.id));
}

function adjacency(edges: GraphEdge[], reverse: boolean): Map<string, string[]> {
  const map = new Map<string, string[]>();
  for (const e of edges) {
    const [from, to] = reverse ? [e.target, e.source] : [e.source, e.target];
    const list = map.get(from) ?? [];
    if (!list.includes(to)) list.push(to);
    map.set(from, list);
  }
  return map;
}

/** Who may be concerned when `id` changes. */
export function impactOf(graph: DependencyGraphData, id: string): Impact {
  const reached = walk(id, adjacency(internal(graph), true));
  const known = new Set([id, ...reached.map((r) => r.id)]);
  const unknown = [...new Set(graph.edges.filter((e) => e.kind === 'unresolved').map((e) => e.source))].filter((s) => !known.has(s)).sort();
  return {
    direct: reached.filter((r) => r.depth === 1).map((r) => r.id),
    indirect: reached.filter((r) => r.depth > 1),
    unknown,
  };
}

/** What `id` needs, directly and through other files. */
export function needsOf(graph: DependencyGraphData, id: string): Needs {
  const reached = walk(id, adjacency(internal(graph), false));
  const own = graph.edges.filter((e) => e.source === id);
  return {
    direct: reached.filter((r) => r.depth === 1).map((r) => r.id),
    indirect: reached.filter((r) => r.depth > 1),
    external: own.filter((e) => e.kind === 'stdlib' || e.kind === 'external'),
    unresolved: own.filter((e) => e.kind === 'unresolved'),
  };
}

export interface FileRole {
  label: string;
  detail?: string;
}

/** Roles read from the analysis: never guessed from a file name. */
export function rolesOf(graph: DependencyGraphData, file: AnalyzedFile | undefined, id: string): FileRole[] {
  const node = graph.nodes.find((n) => n.id === id);
  const roles: FileRole[] = [];
  const entry = graph.entry_points.find((e) => e.path === id);
  if (entry) roles.push({ label: 'Point d’entrée', detail: entry.reason });
  if (node?.test) roles.push({ label: 'Tests' });
  if (node?.in_cycle) roles.push({ label: 'Dans un cycle d’imports' });
  if (node?.unused) roles.push({ label: graph.unused_certainty === 'established' ? 'Importé par aucun module' : 'Peut-être inutilisé', detail: graph.unused_certainty === 'established' ? undefined : graph.unused_reason });
  const importers = internal(graph).filter((e) => e.target === id).length;
  if (importers > 0 && !node?.test) roles.push({ label: `Module utilisé par ${importers} fichier${importers > 1 ? 's' : ''}` });
  if (file && file.category !== 'source') roles.push({ label: `Fichier ${file.category}`, detail: file.note || undefined });
  return roles;
}

export function translatedStatus(files: TranslatedFile[] | undefined, id: string): TranslatedFile | null {
  return files?.find((f) => f.path === id) ?? null;
}
