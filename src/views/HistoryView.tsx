import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { EmptyState, ErrorState, LoadingState } from '../components/StatusView';
import { fetchHistory } from '../lib/api';
import type { TranslationJobRecord } from '../types/api';

export function HistoryView() {
  const [jobs, setJobs] = useState<TranslationJobRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchHistory(50);
      setJobs(res.jobs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors du chargement de l’historique.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            Historique
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Journal SQLite réel des demandes de prévisualisation soumises à l’API locale.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Actualiser
        </button>
      </div>

      {loading ? (
        <LoadingState label="Lecture de l’historique..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void load()} />
      ) : jobs.length === 0 ? (
        <EmptyState
          title="Aucune opération enregistrée"
          description="Lancez une demande depuis l’espace de traduction pour voir le statut réel journalisé dans SQLite."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-500 dark:text-slate-400">
                <th className="px-4 py-3">Date</th>
                <th className="px-4 py-3">Paire</th>
                <th className="px-4 py-3">Fichier</th>
                <th className="px-4 py-3">Statut</th>
                <th className="px-4 py-3">IA</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {jobs.map((job) => (
                <tr key={job.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-mono text-xs text-slate-500 dark:text-slate-400 tabular-nums whitespace-nowrap">
                    {new Date(job.created_at).toLocaleString('fr-FR')}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-800 dark:text-slate-200 whitespace-nowrap">
                    {job.source_language} → {job.target_language}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600 dark:text-slate-400">
                    {job.file_path ?? '—'}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-amber-700 dark:text-amber-400">
                    {job.status}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500 dark:text-slate-400">
                    {job.ai_enabled ? 'Oui' : 'Non'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
