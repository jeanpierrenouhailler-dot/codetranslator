/**
 * Everything the interface says about directions comes from the engine's compatibility matrix
 * (/api/v1/languages/compatibility), itself filled by the conformance suite. Nothing is declared here.
 */
import type { CompatibilityEntry, ConstructStatus, LanguageAdapterInfo } from '../types/api';
import { languageName } from './languages.ts';

export interface Direction {
  source: string;
  target: string;
  status: CompatibilityEntry['status'];
  entry: CompatibilityEntry;
}

export interface PairTotals {
  cases: number;
  passed: number;
  failed: number;
  same: number;
  /** Translated with a warning: what is neither identical nor blocked. */
  warned: number;
  blocked: number;
  recordedAt: string | null;
  current: boolean;
}

/** A direction exists when the engine does not declare it unavailable. */
export function availableDirections(matrix: CompatibilityEntry[]): Direction[] {
  return matrix
    .filter((e) => e.status !== 'unavailable')
    .map((entry) => ({ source: entry.source, target: entry.target, status: entry.status, entry }));
}

export function hasDirection(matrix: CompatibilityEntry[], source: string, target: string): boolean {
  return matrix.some((e) => e.source === source && e.target === target && e.status !== 'unavailable');
}

export function targetsOf(matrix: CompatibilityEntry[], source: string): string[] {
  return availableDirections(matrix).filter((d) => d.source === source).map((d) => d.target);
}

export function sourcesOf(matrix: CompatibilityEntry[], target: string): string[] {
  return availableDirections(matrix).filter((d) => d.target === target).map((d) => d.source);
}

/** Totals of the conformance suite for one direction, or null when it was never run for it. */
export function pairTotals(entry: CompatibilityEntry): PairTotals | null {
  const v = entry.verification;
  if (!v) return null;
  const same = v.constructs.reduce((n, c) => n + c.same, 0);
  const blocked = v.constructs.reduce((n, c) => n + c.blocked.length, 0);
  const cases = v.constructs.reduce((n, c) => n + c.cases, 0);
  return {
    cases: v.cases.total,
    passed: v.cases.passed,
    failed: v.cases.failed,
    same,
    blocked,
    warned: Math.max(0, cases - same - blocked),
    recordedAt: v.recorded_at,
    current: v.results_current,
  };
}

export interface Group {
  language: string;
  others: string[];
}

/** Directions grouped by target (or by source), largest group first, then by name. */
export function groupBy(matrix: CompatibilityEntry[], by: 'target' | 'source'): Group[] {
  const groups = new Map<string, string[]>();
  for (const d of availableDirections(matrix)) {
    const key = by === 'target' ? d.target : d.source;
    const other = by === 'target' ? d.source : d.target;
    groups.set(key, [...(groups.get(key) ?? []), other]);
  }
  return [...groups.entries()]
    .map(([language, others]) => ({ language, others }))
    .sort((a, b) => b.others.length - a.others.length || languageName(a.language).localeCompare(languageName(b.language)));
}

/** Languages that take part in at least one direction, then the others (connector without direction). */
export function languagesInPlay(matrix: CompatibilityEntry[], languages: Pick<LanguageAdapterInfo, 'language_id'>[]): { active: string[]; idle: string[] } {
  const used = new Set(availableDirections(matrix).flatMap((d) => [d.source, d.target]));
  const ids = languages.length ? languages.map((l) => l.language_id) : [...new Set(matrix.flatMap((e) => [e.source, e.target]))];
  return { active: ids.filter((id) => used.has(id)), idle: ids.filter((id) => !used.has(id)) };
}

export interface Totals {
  directions: number;
  cases: number;
  passed: number;
  same: number;
  warned: number;
  blocked: number;
  allCurrent: boolean;
  recordedAt: string | null;
}

export function suiteTotals(matrix: CompatibilityEntry[]): Totals {
  const totals: Totals = { directions: 0, cases: 0, passed: 0, same: 0, warned: 0, blocked: 0, allCurrent: true, recordedAt: null };
  for (const d of availableDirections(matrix)) {
    totals.directions += 1;
    const t = pairTotals(d.entry);
    if (!t) {
      totals.allCurrent = false;
      continue;
    }
    totals.cases += t.cases;
    totals.passed += t.passed;
    totals.same += t.same;
    totals.warned += t.warned;
    totals.blocked += t.blocked;
    totals.allCurrent &&= t.current;
    if (t.recordedAt && (!totals.recordedAt || t.recordedAt > totals.recordedAt)) totals.recordedAt = t.recordedAt;
  }
  return totals;
}

export const CONSTRUCT_LABEL: Record<ConstructStatus, string> = {
  SUPPORTED: 'Pris en charge',
  PARTIAL: 'Partiel',
  UNSUPPORTED: 'Non pris en charge',
  NOT_VERIFIED: 'Non vérifié',
};

export const directionLabel = (source: string, target: string): string => `${languageName(source)} → ${languageName(target)}`;

/** Why a direction cannot be chosen, in words the engine's matrix justifies. */
export function unavailableReason(matrix: CompatibilityEntry[], source: string, target: string): string {
  if (source === target) return 'Même langage que la source.';
  const targets = targetsOf(matrix, source);
  if (targets.length === 0) return `Le moteur ne traduit pas encore depuis ${languageName(source)}.`;
  return `Pas de sens ${directionLabel(source, target)} dans le moteur. Depuis ${languageName(source)} : ${targets.map(languageName).join(', ')}.`;
}
