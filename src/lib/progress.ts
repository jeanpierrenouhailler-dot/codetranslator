/**
 * "Petites réussites" of the discovery path: a few booleans kept in this browser only
 * (localStorage), never sent to the server. No points, no ranking, nothing personal.
 */

export type MilestoneId = 'first_translation' | 'blocked_read' | 'ir_seen' | 'sandbox_compared' | 'graph_explored' | 'three_directions';

export interface Milestone {
  id: MilestoneId;
  title: string;
  hint: string;
}

export const MILESTONES: Milestone[] = [
  { id: 'first_translation', title: 'Première traduction', hint: 'Traduisez un exemple dans l’espace de traduction.' },
  { id: 'blocked_read', title: 'Un refus compris', hint: 'Lancez l’exemple « bloqué » et lisez l’explication.' },
  { id: 'ir_seen', title: 'L’IR vue de près', hint: 'Affichez l’IR produite par une traduction.' },
  { id: 'three_directions', title: 'Trois sens essayés', hint: 'Traduisez dans trois sens différents.' },
  { id: 'sandbox_compared', title: 'Comportements comparés', hint: 'Comparez la source et la cible dans la sandbox.' },
  { id: 'graph_explored', title: 'Un projet exploré', hint: 'Ouvrez le graphe des dépendances d’un projet.' },
];

export interface ProgressState {
  done: MilestoneId[];
  /** Directions translated at least once, as "source->target": only to count three. */
  directions: string[];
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
    return {
      done: Array.isArray(value.done) ? value.done.filter((id): id is MilestoneId => known.has(id as MilestoneId)) : [],
      directions: Array.isArray(value.directions) ? value.directions.filter((d) => typeof d === 'string').slice(0, 50) : [],
    };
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

export function onProgressChange(listener: () => void): () => void {
  window.addEventListener(EVENT, listener);
  window.addEventListener('storage', listener);
  return () => {
    window.removeEventListener(EVENT, listener);
    window.removeEventListener('storage', listener);
  };
}
