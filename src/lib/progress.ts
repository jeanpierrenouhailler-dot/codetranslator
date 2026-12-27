/**
 * "Petites réussites" of the discovery path: a few booleans kept in this browser only
 * (localStorage), never sent to the server. No points, no ranking, nothing personal.
 */

export type MilestoneId =
  | 'first_translation'
  | 'blocked_read'
  | 'ir_seen'
  | 'sandbox_compared'
  | 'graph_explored'
  | 'three_directions'
  | 'comparison_seen'
  | 'diagnostic_understood'
  | 'lab_tried';

export interface Milestone {
  id: MilestoneId;
  title: string;
  hint: string;
}

export const MILESTONES: Milestone[] = [
  { id: 'first_translation', title: 'Première traduction', hint: 'Traduisez un exemple dans l’espace de traduction.' },
  { id: 'blocked_read', title: 'Un refus compris', hint: 'Lancez l’exemple « bloqué » et lisez l’explication.' },
  { id: 'ir_seen', title: 'L’IR vue de près', hint: 'Ouvrez l’explorateur de l’IR et sélectionnez un nœud.' },
  { id: 'three_directions', title: 'Trois sens essayés', hint: 'Traduisez dans trois sens différents.' },
  { id: 'sandbox_compared', title: 'Comportements comparés', hint: 'Comparez la source et la cible dans la sandbox.' },
  { id: 'graph_explored', title: 'Un projet exploré', hint: 'Sélectionnez un fichier dans le graphe des dépendances d’un projet.' },
  { id: 'comparison_seen', title: 'Une transformation suivie', hint: 'Dans « Ligne par ligne », sélectionnez une instruction et regardez ce qu’elle devient.' },
  { id: 'diagnostic_understood', title: 'Un diagnostic décortiqué', hint: 'Ouvrez « Comprendre » sur un diagnostic du moteur.' },
  { id: 'lab_tried', title: 'Une expérience au laboratoire', hint: 'Modifiez un exemple du laboratoire et traduisez-le.' },
];

export interface ProgressState {
  done: MilestoneId[];
  /** Directions translated at least once, as "source->target": only to count three. */
  directions: string[];
  /** The person chose to hide the path and its notes; resumed at any time. */
  hidden?: boolean;
  /** Milestones whose "new discovery" note was already shown or closed. */
  noticed?: MilestoneId[];
}

export const EMPTY_PROGRESS: ProgressState = { done: [], directions: [] };
const KEY = 'ct-discovery';
const EVENT = 'ct-discovery-change';

export function withMilestone(state: ProgressState, id: MilestoneId): ProgressState {
  return state.done.includes(id) ? state : { ...state, done: [...state.done, id] };
}

export function withDirection(state: ProgressState, direction: string): ProgressState {
  const directions = state.directions.includes(direction) ? state.directions : [...state.directions, direction];
  const next = { ...state, directions };
  return directions.length >= 3 ? withMilestone(next, 'three_directions') : next;
}

export function parseProgress(raw: string | null): ProgressState {
  if (!raw) return EMPTY_PROGRESS;
  try {
    const value = JSON.parse(raw) as Partial<ProgressState>;
    const known = new Set(MILESTONES.map((m) => m.id));
    const ids = (list: unknown) => (Array.isArray(list) ? list.filter((id): id is MilestoneId => known.has(id as MilestoneId)) : []);
    const state: ProgressState = {
      done: ids(value.done),
      directions: Array.isArray(value.directions) ? value.directions.filter((d) => typeof d === 'string').slice(0, 50) : [],
    };
    // Kept only once set, so that an older record reads back as it was.
    if (value.hidden === true) state.hidden = true;
    if (Array.isArray(value.noticed)) state.noticed = ids(value.noticed);
    return state;
  } catch {
    return EMPTY_PROGRESS;
  }
}

function storage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage;
  } catch {
    return null;
  }
}

export function loadProgress(): ProgressState {
  return parseProgress(storage()?.getItem(KEY) ?? null);
}

function save(next: ProgressState): void {
  storage()?.setItem(KEY, JSON.stringify(next));
  window.dispatchEvent(new Event(EVENT));
}

export function markMilestone(id: MilestoneId): void {
  const current = loadProgress();
  const next = withMilestone(current, id);
  if (next !== current) save(next);
}

export function markDirection(source: string, target: string): void {
  save(withMilestone(withDirection(loadProgress(), `${source}->${target}`), 'first_translation'));
}

export function resetProgress(): void {
  save(EMPTY_PROGRESS);
}

export function withHidden(state: ProgressState, hidden: boolean): ProgressState {
  return { ...state, hidden };
}

export function setPathHidden(hidden: boolean): void {
  save(withHidden(loadProgress(), hidden));
}

/** Milestones reached but not yet announced: the "new discovery" note shows the first one. */
export function unnoticed(state: ProgressState): MilestoneId[] {
  if (state.hidden) return [];
  const noticed = new Set(state.noticed ?? []);
  return state.done.filter((id) => !noticed.has(id));
}

export function withNoticed(state: ProgressState, id: MilestoneId): ProgressState {
  const noticed = state.noticed ?? [];
  return noticed.includes(id) ? state : { ...state, noticed: [...noticed, id] };
}

export function markNoticed(id: MilestoneId): void {
  save(withNoticed(loadProgress(), id));
}

/** The next step of the path that was not done yet, in the order of MILESTONES. */
export function nextMilestone(state: ProgressState): Milestone | null {
  return MILESTONES.find((m) => !state.done.includes(m.id)) ?? null;
}

export function onProgressChange(listener: () => void): () => void {
  window.addEventListener(EVENT, listener);
  window.addEventListener('storage', listener);
  return () => {
    window.removeEventListener(EVENT, listener);
    window.removeEventListener('storage', listener);
  };
}
