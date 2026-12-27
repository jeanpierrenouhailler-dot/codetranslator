import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import {
  fetchCapabilities,
  fetchCompatibility,
  fetchHealth,
  fetchLanguages,
} from '../lib/api';
import type {
  CompatibilityEntry,
  EngineCapabilities,
  HealthResponse,
  LanguageAdapterInfo,
  NavSection,
} from '../types/api';
import { ErrorState, LoadingState, NoticeBanner } from '../components/StatusView';

export function DashboardView({ onNavigate }: { onNavigate: (s: NavSection) => void }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [capabilities, setCapabilities] = useState<EngineCapabilities | null>(null);
  const [languages, setLanguages] = useState<LanguageAdapterInfo[]>([]);
  const [matrix, setMatrix] = useState<CompatibilityEntry[]>([]);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, c, l, m] = await Promise.all([
        fetchHealth(),
        fetchCapabilities(),
        fetchLanguages(),
        fetchCompatibility(),
      ]);
      setHealth(h);
      setCapabilities(c);
      setLanguages(l.languages);
      setMatrix(m.matrix);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de contacter l’API locale.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) return <LoadingState label="Chargement du tableau de bord..." />;
  if (error || !health || !capabilities) {
    return <ErrorState message={error ?? 'Réponse incomplète du serveur.'} onRetry={() => void load()} />;
  }

  const metrics = [
    { label: 'Projets enregistrés', value: health.persistence.projects_count },
    { label: 'Entrées d’historique', value: health.persistence.jobs_count },
    { label: 'Connecteurs chargés', value: capabilities.registered_languages },
    { label: 'Version schéma IR', value: health.ir_schema_version },
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            Tableau de bord
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Données temps réel lues depuis l’API locale et la base SQLite.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Actualiser
        </button>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {metrics.map((metric) => (
          <div
            key={metric.label}
            className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5"
          >
            <p className="text-xs text-slate-500 dark:text-slate-400">{metric.label}</p>
            <p className="mt-2 font-mono text-2xl font-semibold text-slate-900 dark:text-slate-100 tabular-nums">
              {metric.value}
            </p>
          </div>
        ))}
      </section>

      <NoticeBanner
        tone="info"
        title="Moteur déterministe Python ↔ TypeScript, Python → JavaScript, Python → Java, Python → C++, Python → Rust, JavaScript → TypeScript, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin, Java → Python, PHP → Python, R → Python, MATLAB → Python, C# → Java et C# → Python actif sans IA"
      >
        Passerelle unique : <code className="font-mono">{health.engine_source_of_truth ?? 'engine.cli'}</code> ·
        Assistance IA : {health.ai_enabled ? 'activée (aucun envoi automatique)' : 'désactivée'} ·
        Isolation sandbox : {health.sandbox_isolation_available ? 'disponible' : 'indisponible, exécutions refusées'}.
      </NoticeBanner>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Connecteurs de langage
            </h2>
            <button
              type="button"
              onClick={() => onNavigate('engine')}
              className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap shrink-0"
            >
              Détails moteur
            </button>
          </div>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {languages.map((lang) => (
              <div key={lang.language_id} className="py-3 space-y-1">
                <div className="flex items-center justify-between gap-2 text-sm">
                  <span className="font-medium text-slate-900 dark:text-slate-100">
                    {lang.display_name}
                  </span>
                  <span className="font-mono text-xs text-amber-700 dark:text-amber-400">
                    {lang.status}
                  </span>
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  ID : {lang.language_id} · v{lang.version} · Extensions : {lang.file_extensions.join(', ')}
                </p>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Matrice de compatibilité (extrait)
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                  <th className="py-2 pr-3 font-medium">Paire</th>
                  <th className="py-2 pr-3 font-medium">Statut</th>
                  <th className="py-2 font-medium">Vérification</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                {matrix.map((entry) => (
                  <tr key={`${entry.source}-${entry.target}`}>
                    <td className="py-2.5 pr-3 font-mono">
                      {entry.source} → {entry.target}
                    </td>
                    <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">{entry.status}</td>
                    <td className="py-2.5">
                      {entry.verification
                        ? `${entry.verification.label} (${entry.verification.cases.passed}/${entry.verification.cases.total} cas)`
                        : entry.conformance_tests_passed ? 'Conforme' : 'Non vérifié'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  );
}
