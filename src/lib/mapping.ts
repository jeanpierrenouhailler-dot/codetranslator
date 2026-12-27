/**
 * Source ↔ target correspondences, read from the engine (contract translation-mapping 1.0.0).
 * Nothing here guesses a correspondence: an element without one is shown as such, never placed by its line.
 */
import type { DiagnosticItem } from '../types/api';
import type { MappingEntry, MappingState, MappedNodeType, TargetRange, TranslationMapping } from '../types/mapping';

export type Usable =
  | { ok: true; entries: MappingEntry[] }
  | { ok: false; state: 'not_translated' | 'unavailable' | 'stale' | 'error'; reason: string };

/** The correspondences apply only to the target code they were computed on. */
export function usableMapping(mapping: TranslationMapping | null, shownTarget: string | null | undefined): Usable {
  if (!mapping) return { ok: false, state: 'error', reason: 'Correspondances non reçues.' };
  if (mapping.contract !== 'translation-mapping' || !mapping.version.startsWith('1.')) {
    return { ok: false, state: 'error', reason: `Contrat inconnu (${mapping.contract} ${mapping.version}) : rien n’est affiché.` };
  }
  if (mapping.status === 'not_translated') {
    return { ok: false, state: 'not_translated', reason: mapping.reason ?? 'Pas de code cible.' };
  }
  if (mapping.status !== 'available') {
    return { ok: false, state: 'unavailable', reason: mapping.reason ?? 'Correspondances indisponibles.' };
  }
  if (!shownTarget || mapping.translated_code !== shownTarget) {
    return {
      ok: false,
      state: 'stale',
      reason: 'Le code cible affiché n’est pas celui sur lequel les correspondances ont été calculées : retraduisez pour les obtenir.',
    };
  }
  return { ok: true, entries: mapping.entries };
}

const FRAGMENTS: ReadonlySet<MappedNodeType> = new Set(['expression', 'parameter']);
const SUBPARTS: ReadonlySet<MappedNodeType> = new Set(['condition', 'loop', 'return', 'exception']);

function sameSpan(a: MappingEntry, b: MappingEntry): boolean {
  return (
    !!a.source &&
    !!b.source &&
    a.source.start.line === b.source.start.line &&
    a.source.start.column === b.source.start.column &&
    a.source.end.line === b.source.end.line &&
    a.source.end.column === b.source.end.column
  );
}

/** Elements one can select and step through: whole instructions and declarations, without duplicates. */
export function navigable(entries: MappingEntry[]): MappingEntry[] {
  const blocks = entries.filter((e) => e.source && !FRAGMENTS.has(e.node_type));
  const kept = blocks.filter(
    (e) => !SUBPARTS.has(e.node_type) || !blocks.some((o) => o !== e && !SUBPARTS.has(o.node_type) && sameSpan(o, e))
  );
  return kept.sort(
    (a, b) =>
      a.source!.start.line - b.source!.start.line ||
      a.source!.start.column - b.source!.start.column ||
      spanSize(b) - spanSize(a)
  );
}

export function spanSize(e: MappingEntry): number {
  if (!e.source) return Number.MAX_SAFE_INTEGER;
  return (e.source.end.line - e.source.start.line) * 100_000 + (e.source.end.column - e.source.start.column);
}

function contains(e: MappingEntry, line: number, column: number): boolean {
  if (!e.source) return false;
  const { start, end } = e.source;
  if (line < start.line || line > end.line) return false;
  if (line === start.line && column < start.column) return false;
  if (line === end.line && column > end.column) return false;
  return true;
}

/** The innermost element of the source at a position, or null: no element is placed there by guess. */
export function entryAt(order: MappingEntry[], line: number, column: number): MappingEntry | null {
  let best: MappingEntry | null = null;
  for (const e of order) {
    if (contains(e, line, column) && (!best || spanSize(e) < spanSize(best))) best = e;
  }
  if (best) return best;
  // A click after the end of a line still belongs to the element of that line, when exactly one ends there.
  const onLine = order.filter((e) => e.source && e.source.start.line <= line && e.source.end.line >= line);
  if (!onLine.length) return null;
  return onLine.reduce((a, b) => (spanSize(b) < spanSize(a) ? b : a));
}

function lines(t: TargetRange): number {
  return t.end_line - t.start_line;
}

/** Elements whose target part holds this target line, innermost first. */
export function entriesAtTarget(order: MappingEntry[], line: number): MappingEntry[] {
  const hits = order.filter(
    (e) => (e.state === 'exact' || e.state === 'multiple') && e.targets.some((t) => t.start_line <= line && line <= t.end_line)
  );
  const width = (e: MappingEntry) =>
    Math.min(...e.targets.filter((t) => t.start_line <= line && line <= t.end_line).map(lines));
  return hits.sort((a, b) => width(a) - width(b) || spanSize(a) - spanSize(b));
}

export function neighbour(order: MappingEntry[], currentId: string | null, step: 1 | -1): MappingEntry | null {
  if (!order.length) return null;
  const index = order.findIndex((e) => e.ir_id === currentId);
  if (index === -1) return step === 1 ? order[0] : order[order.length - 1];
  const next = index + step;
  return next >= 0 && next < order.length ? order[next] : null;
}

/** Parent, children and fragments of an element, as the engine recorded them. */
export function relations(entry: MappingEntry, entries: MappingEntry[], order: MappingEntry[]) {
  const byId = new Map(entries.map((e) => [e.ir_id, e]));
  const inOrder = new Set(order.map((e) => e.ir_id));
  const navigableAncestor = (id: string | null): MappingEntry | null => {
    let current = id ? byId.get(id) ?? null : null;
    while (current && !inOrder.has(current.ir_id)) current = current.parent ? byId.get(current.parent) ?? null : null;
    return current;
  };
  const parent = navigableAncestor(entry.parent);
  const children = order.filter((e) => e !== entry && navigableAncestor(e.parent)?.ir_id === entry.ir_id);
  const fragments = entries.filter(
    (e) => FRAGMENTS.has(e.node_type) && e.state === 'exact' && navigableAncestor(e.parent)?.ir_id === entry.ir_id
  );
  return { parent, children, fragments };
}

export function diagnosticsOf(entry: MappingEntry, diagnostics: DiagnosticItem[]): DiagnosticItem[] {
  return diagnostics.filter((d) => d.location && contains(entry, d.location.start.line, d.location.start.column));
}

export function entryForDiagnostic(order: MappingEntry[], diagnostic: DiagnosticItem): MappingEntry | null {
  if (!diagnostic.location) return null;
  return entryAt(order, diagnostic.location.start.line, diagnostic.location.start.column);
}

export const STATE_LABEL: Record<MappingState | 'none' | 'not_translated' | 'error', string> = {
  exact: 'Correspondance exacte',
  partial: 'Correspondance partielle',
  multiple: 'Plusieurs éléments associés',
  unavailable: 'Correspondance précise non disponible',
  none: 'Correspondance précise non disponible',
  not_translated: 'Code non encore traduit',
  error: 'Erreur de traduction',
};

export const STATE_HELP: Record<MappingState | 'none', string> = {
  exact: 'Le générateur a écrit ce texte pour cet élément, et il se trouve à un seul endroit du code cible.',
  partial:
    'Le texte écrit pour cet élément n’a pas pu être situé seul (absent, ou présent à plusieurs endroits) : seule la partie qui l’englobe est connue.',
  multiple: 'Le générateur a écrit cet élément à plusieurs endroits du code cible ; chacun est montré.',
  unavailable: 'Le générateur a traité cet élément, mais son texte n’a pas été retrouvé dans le code cible.',
  none: 'Le moteur n’a pas relié cette partie du source à un endroit précis du code cible. Aucune relation n’est supposée.',
};

export const NODE_LABEL: Record<MappedNodeType, string> = {
  function: 'Fonction',
  method: 'Méthode',
  class: 'Classe',
  statement: 'Instruction',
  variable: 'Variable',
  constant: 'Constante',
  import: 'Import',
  condition: 'Condition',
  loop: 'Boucle',
  return: 'Retour',
  exception: 'Exception',
  expression: 'Expression',
  parameter: 'Paramètre',
};

const STATEMENT_KIND: Record<string, string> = {
  expression: 'Instruction-expression',
  assignment: 'Affectation',
  return: 'Retour de valeur',
  condition: 'Condition',
  loop: 'Boucle',
  exception: 'Gestion d’exception',
  declaration: 'Déclaration',
  break: 'Sortie de boucle',
  continue: 'Passage au tour suivant',
  comment: 'Commentaire',
  raw: 'Texte conservé tel quel',
};

export function entryTitle(e: MappingEntry): string {
  const base = e.node_type === 'statement' && e.kind ? STATEMENT_KIND[e.kind] ?? `Instruction (${e.kind})` : NODE_LABEL[e.node_type];
  return e.name ? `${base} « ${e.name} »` : base;
}

export function sourceLabel(e: MappingEntry): string {
  if (!e.source) return 'position inconnue';
  const { start, end } = e.source;
  return start.line === end.line ? `L${start.line}` : `L${start.line}–${end.line}`;
}

export function targetLabel(e: MappingEntry): string {
  if (!e.targets.length) return '—';
  return e.targets.map((t) => (t.start_line === t.end_line ? `L${t.start_line}` : `L${t.start_line}–${t.end_line}`)).join(', ');
}

/** Text of a target part, as the engine produced it. */
export function targetText(code: string, t: TargetRange): string {
  const rows = code.split('\n').slice(t.start_line - 1, t.end_line);
  if (t.start_column !== undefined && t.end_column !== undefined && rows.length === 1) {
    return rows[0].slice(t.start_column - 1, t.end_column - 1);
  }
  return rows.join('\n');
}

export function sourceText(code: string, e: MappingEntry): string {
  if (!e.source) return '';
  const rows = code.split('\n').slice(e.source.start.line - 1, e.source.end.line);
  if (!rows.length) return '';
  if (rows.length === 1) return rows[0].slice(e.source.start.column - 1, e.source.end.column - 1);
  rows[0] = rows[0].slice(e.source.start.column - 1);
  rows[rows.length - 1] = rows[rows.length - 1].slice(0, e.source.end.column - 1);
  return rows.join('\n');
}
