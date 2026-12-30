import { useEffect, useMemo, useState } from 'react';
import { ChevronDown, FileCode2, FolderKanban, Search, X } from 'lucide-react';
import { EmptyState, ErrorState, LoadingState } from '../components/StatusView';
import { Badge, CARD, Direction, PageHeader, RefreshButton, SECONDARY } from '../components/ui';
import { formatDay } from '../components/charts/ActivityChart';
import { fetchHistory } from '../lib/api';
import { EMPTY_FILTER, type HistoryFilter, facets, filterJobs, groupByDay, jobStatusLabel } from '../lib/history';
import { directionLabel } from '../lib/compat';
import type { Navigate, TranslationJobRecord } from '../types/api';

const LIMIT = 200;
const TONE: Record<string, 'success' | 'muted' | 'danger' | 'warn'> = { completed: 'success', blocked: 'muted', error: 'danger' };
const DOT: Record<string, string> = { completed: 'bg-teal-500', blocked: 'bg-slate-400', error: 'bg-red-500' };
const FIELD = 'rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-indigo-500';

export function HistoryView({ onNavigate }: { onNavigate: Navigate }) {
  const [jobs, setJobs] = useState<TranslationJobRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<HistoryFilter>(EMPTY_FILTER);
  const [open, setOpen] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setJobs((await fetchHistory(LIMIT)).jobs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors du chargement de l’historique.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const options = useMemo(() => facets(jobs), [jobs]);
  const shown = useMemo(() => filterJobs(jobs, filter), [jobs, filter]);
  const days = useMemo(() => groupByDay(shown), [shown]);
  const filtered = filter.query !== '' || filter.status !== '' || filter.direction !== '' || filter.origin !== '';
  const set = (patch: Partial<HistoryFilter>) => setFilter((f) => ({ ...f, ...patch }));

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        eyebrow="Suivi"
        title="Historique"
        description={`Les demandes de traduction et d’analyse enregistrées dans la base SQLite locale (les ${LIMIT} plus récentes).`}
        actions={<RefreshButton onClick={() => void load()} />}
      />

      {loading ? (
        <LoadingState label="Lecture de l’historique…" />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void load()} />
      ) : jobs.length === 0 ? (
        <EmptyState
          title="Aucune opération enregistrée"
          description="Chaque traduction lancée depuis l’espace de traduction ou un projet s’inscrit ici, avec son sens, son fichier et son statut réel."
          action={
            <button type="button" onClick={() => onNavigate('translate')} className={SECONDARY}>
              Ouvrir l’espace de traduction
            </button>
          }
        />
      ) : (
        <>
          <section data-demo-id="filtres-historique" aria-label="Filtres" className={`${CARD} grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-[minmax(0,2fr)_repeat(3,minmax(0,1fr))]`}>
            <label className="relative flex flex-col gap-1 text-xs font-medium text-muted">
              Rechercher
              <Search className="pointer-events-none absolute bottom-2.5 left-3 h-4 w-4" aria-hidden="true" />
              <input
                type="search"
                data-demo-id="recherche-historique"
                value={filter.query}
                onChange={(e) => set({ query: e.target.value })}
                placeholder="Fichier, langage, statut…"
                className={`${FIELD} pl-9`}
              />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Statut
              <select value={filter.status} onChange={(e) => set({ status: e.target.value })} className={FIELD}>
                <option value="">Tous</option>
                {options.statuses.map((s) => (
                  <option key={s} value={s}>{jobStatusLabel(s)}</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Sens
              <select value={filter.direction} onChange={(e) => set({ direction: e.target.value })} className={FIELD}>
                <option value="">Tous</option>
                {options.directions.map((d) => {
                  const [s, t] = d.split('->');
                  return <option key={d} value={d}>{directionLabel(s, t)}</option>;
                })}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Origine
              <select value={filter.origin} onChange={(e) => set({ origin: e.target.value as HistoryFilter['origin'] })} className={FIELD}>
                <option value="">Toutes</option>
                <option value="file">Fichier seul</option>
                <option value="project">Projet</option>
              </select>
            </label>
          </section>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted" aria-live="polite">
            <span>
              {shown.length} demande{shown.length > 1 ? 's' : ''} sur {jobs.length}
            </span>
            {filtered && (
              <button type="button" onClick={() => setFilter(EMPTY_FILTER)} className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
                <X className="h-3.5 w-3.5" aria-hidden="true" /> Effacer les filtres
              </button>
            )}
          </div>

          {shown.length === 0 ? (
            <EmptyState title="Aucune demande ne correspond" description="Modifiez la recherche ou les filtres." />
          ) : (
            <ol data-demo-id="chronologie" className="space-y-6" aria-label="Chronologie">
              {days.map(({ day, jobs: items }) => (
                <li key={day}>
                  <h2 className="sticky top-14 z-10 mb-2 inline-block rounded-full border border-line bg-canvas/90 px-3 py-0.5 text-xs font-semibold text-ink backdrop-blur first-letter:uppercase">
                    {formatDay(day)} · {items.length}
                  </h2>
                  <ol className="relative ml-3 space-y-2 border-l-2 border-line pl-5">
                    {items.map((job) => {
                      const expanded = open === job.id;
                      return (
                        <li key={job.id} className="relative">
                          <span
                            aria-hidden="true"
                            className={`absolute -left-[27px] top-4 h-3 w-3 rounded-full ring-4 ring-canvas ${DOT[job.status] ?? 'bg-amber-400'}`}
                          />
                          <div className={`${CARD} p-3`}>
                            <button
                              type="button"
                              onClick={() => setOpen(expanded ? null : job.id)}
                              aria-expanded={expanded}
                              className="flex w-full flex-wrap items-center gap-x-3 gap-y-2 text-left"
                            >
                              <time dateTime={job.created_at} className="w-12 shrink-0 font-mono text-xs tabular-nums text-muted">
                                {new Date(job.created_at).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}
                              </time>
                              <Direction source={job.source_language} target={job.target_language} />
                              <span className="inline-flex min-w-0 flex-1 items-center gap-1.5 truncate font-mono text-xs text-muted">
                                {job.project_id ? <FolderKanban className="h-3.5 w-3.5 shrink-0" aria-hidden="true" /> : <FileCode2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
                                <span className="truncate">{job.file_path ?? '—'}</span>
                              </span>
                              <Badge tone={TONE[job.status] ?? 'warn'}>{jobStatusLabel(job.status)}</Badge>
                              <ChevronDown className={`h-4 w-4 shrink-0 text-muted transition-transform ${expanded ? 'rotate-180' : ''}`} aria-hidden="true" />
                              <span className="sr-only">{expanded ? 'Masquer les détails' : 'Afficher les détails'}</span>
                            </button>
                            {expanded && (
                              <dl className="ct-rise mt-3 grid gap-x-6 gap-y-1.5 border-t border-line pt-3 text-xs sm:grid-cols-2">
                                {[
                                  ['Identifiant', <span className="break-all font-mono">{job.id}</span>],
                                  ['Origine', job.project_id ? <>Projet <span className="break-all font-mono">{job.project_id}</span></> : 'Fichier seul'],
                                  ['Fichier', <span className="break-all font-mono">{job.file_path ?? '—'}</span>],
                                  ['Statut enregistré', <span className="font-mono">{job.status}</span>],
                                  ['Assistance IA', job.ai_enabled ? 'Oui' : 'Non'],
                                  ['Créée le', new Date(job.created_at).toLocaleString('fr-FR')],
                                  ['Mise à jour', new Date(job.updated_at).toLocaleString('fr-FR')],
                                  ...(job.error_message ? [['Message', <span className="text-danger">{job.error_message}</span>]] : []),
                                ].map(([label, value]) => (
                                  <div key={String(label)} className="flex gap-2">
                                    <dt className="w-32 shrink-0 text-muted">{label}</dt>
                                    <dd className="min-w-0 text-ink">{value}</dd>
                                  </div>
                                ))}
                                {!job.project_id && (
                                  <div className="sm:col-span-2">
                                    <button
                                      type="button"
                                      onClick={() => onNavigate('translate', { source: job.source_language, target: job.target_language })}
                                      className="mt-1 text-xs font-medium text-accent hover:underline"
                                    >
                                      Rouvrir le sens {directionLabel(job.source_language, job.target_language)} dans l’espace de traduction
                                    </button>
                                  </div>
                                )}
                              </dl>
                            )}
                          </div>
                        </li>
                      );
                    })}
                  </ol>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </div>
  );
}
