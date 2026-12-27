/** Filters, search and grouping of the history (/api/v1/history), as recorded by SQLite. */
import type { TranslationJobRecord } from '../types/api';
import { languageName } from './languages.ts';

export interface HistoryFilter {
  query: string;
  status: string; // '' = all
  direction: string; // 'source->target' or ''
  origin: '' | 'file' | 'project';
}

export const EMPTY_FILTER: HistoryFilter = { query: '', status: '', direction: '', origin: '' };

export const directionKey = (job: Pick<TranslationJobRecord, 'source_language' | 'target_language'>) =>
  `${job.source_language}->${job.target_language}`;

export function filterJobs(jobs: TranslationJobRecord[], filter: HistoryFilter): TranslationJobRecord[] {
  const query = filter.query.trim().toLocaleLowerCase('fr');
  return jobs.filter((job) => {
    if (filter.status && job.status !== filter.status) return false;
    if (filter.direction && directionKey(job) !== filter.direction) return false;
    if (filter.origin === 'project' && !job.project_id) return false;
    if (filter.origin === 'file' && job.project_id) return false;
    if (!query) return true;
    const haystack = [
      job.file_path ?? '',
      job.source_language,
      job.target_language,
      languageName(job.source_language),
      languageName(job.target_language),
      job.status,
      job.error_message ?? '',
    ]
      .join(' ')
      .toLocaleLowerCase('fr');
    return haystack.includes(query);
  });
}

/** Distinct values present in the history, for the filter menus: nothing that does not occur. */
export function facets(jobs: TranslationJobRecord[]): { statuses: string[]; directions: string[] } {
  return {
    statuses: [...new Set(jobs.map((j) => j.status))].sort(),
    directions: [...new Set(jobs.map(directionKey))].sort(),
  };
}

/** Local calendar day of a date, as YYYY-MM-DD. */
export function dayKey(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'inconnu';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Jobs grouped by day, most recent day first, order kept inside a day. */
export function groupByDay(jobs: TranslationJobRecord[]): Array<{ day: string; jobs: TranslationJobRecord[] }> {
  const groups = new Map<string, TranslationJobRecord[]>();
  const sorted = [...jobs].sort((a, b) => b.created_at.localeCompare(a.created_at));
  for (const job of sorted) {
    const key = dayKey(job.created_at);
    groups.set(key, [...(groups.get(key) ?? []), job]);
  }
  return [...groups.entries()].map(([day, items]) => ({ day, jobs: items }));
}

/** Count per day and status over the last `days` days ending today (days without activity count 0). */
export function dailyActivity(
  jobs: TranslationJobRecord[],
  days: number,
  today: Date = new Date()
): Array<{ day: string; total: number; byStatus: Record<string, number> }> {
  const result: Array<{ day: string; total: number; byStatus: Record<string, number> }> = [];
  const index = new Map<string, (typeof result)[number]>();
  for (let i = days - 1; i >= 0; i -= 1) {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
    const entry = { day: dayKey(d.toISOString()), total: 0, byStatus: {} as Record<string, number> };
    result.push(entry);
    index.set(entry.day, entry);
  }
  for (const job of jobs) {
    const entry = index.get(dayKey(job.created_at));
    if (!entry) continue;
    entry.total += 1;
    entry.byStatus[job.status] = (entry.byStatus[job.status] ?? 0) + 1;
  }
  return result;
}

export const JOB_STATUS_LABEL: Record<string, string> = {
  completed: 'Terminée',
  blocked: 'Bloquée',
  error: 'Erreur',
  unavailable: 'Indisponible',
  not_implemented: 'Non implémentée',
  experimental: 'Expérimentale',
};

export const jobStatusLabel = (status: string) => JOB_STATUS_LABEL[status] ?? status;
