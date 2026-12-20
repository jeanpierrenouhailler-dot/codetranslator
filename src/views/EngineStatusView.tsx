import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { ErrorState, LoadingState } from '../components/StatusView';
import { fetchCapabilities, fetchCompatibility, fetchHealth, fetchLanguages, fetchSandbox } from '../lib/api';
import { CompatibilityMatrix } from '../components/CompatibilityMatrix';
import { SandboxPanel } from '../components/ValidationReport';
import type { SandboxStatus } from '../types/validation';
import type { CompatibilityEntry, EngineCapabilities, HealthResponse, LanguageAdapterInfo } from '../types/api';

export function EngineStatusView() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [caps, setCaps] = useState<EngineCapabilities | null>(null);
  const [languages, setLanguages] = useState<LanguageAdapterInfo[]>([]);

  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [matrix, setMatrix] = useState<CompatibilityEntry[]>([]);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, c, l, s, m] = await Promise.all([
        fetchHealth(),
        fetchCapabilities(),
        fetchLanguages(),
        fetchSandbox(),
        fetchCompatibility(),
      ]);
      setMatrix(m.matrix);
      setSandbox(s);
      setHealth(h);
      setCaps(c);
      setLanguages(l.languages);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur de lecture du moteur.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) return <LoadingState label="Interrogation de l’état du moteur..." />;
  if (error || !health || !caps) {
    return <ErrorState message={error ?? 'Impossible de lire l’état du moteur.'} onRetry={() => void load()} />;
  }

  const rows = [
    ['Version du moteur', health.engine_version],
    ['Version du schéma IR', health.ir_schema_version],
    ['Phase active', caps.phase],
    ['Source de vérité moteur', health.engine_source_of_truth ?? 'python3 -m engine.cli'],
    ['Service passerelle', health.service],
    ['Référence FastAPI', health.fastapi_reference ?? 'backend/api/app.py'],
    ['Persistance SQLite', health.persistence.ready ? 'Prête' : 'Indisponible'],
    ['Dépendance IA requise', caps.ai_required ? 'Oui' : 'Non'],
    ['IA activée', health.ai_enabled ? `Oui (${health.ai_provider})` : 'Non (désactivée)'],
    ['Analyse syntaxique', caps.supports_syntax_analysis ? 'Oui (Python / TypeScript)' : 'Non'],
    ['Analyse sémantique', caps.supports_semantic_analysis ? 'Oui' : 'Non'],
    ['Traduction bidirectionnelle', caps.supports_translation_preview ? 'Oui (sous-ensemble défini, voir la matrice)' : 'Non'],
    ['Traduction projet complet', caps.supports_full_project_translation ? 'Oui (sous-ensemble défini, voir la matrice)' : 'Non'],
    ['Tree-sitter Python installé', caps.tree_sitter?.python_grammar_installed ? 'Oui' : 'Non (fallback ast stdlib)'],
    ['Tree-sitter TS installé', caps.tree_sitter?.typescript_grammar_installed ? 'Oui' : 'Non (fallback parser récursif)'],
    ['Isolation Sandbox active', health.sandbox_isolation_available ? 'Oui' : 'Non (exécution interdite)'],
    ['Appels réseau sortants', health.network_calls_allowed ? 'Autorisés' : 'Interdits par défaut'],
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            État du moteur
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Capacités déclarées par <code className="font-mono">/api/v1/health</code> et{' '}
            <code className="font-mono">/api/v1/translation/capabilities</code>.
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

      <section className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Exécution isolée</h2>
        {sandbox ? <SandboxPanel status={sandbox} /> : <p className="text-sm text-slate-500 dark:text-slate-400">Vérification de la sandbox…</p>}
      </section>

      <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-500 dark:text-slate-400">
              <th className="px-4 py-3">Propriété</th>
              <th className="px-4 py-3">Valeur réelle</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {rows.map(([label, value]) => (
              <tr key={label}>
                <td className="px-4 py-2.5 text-slate-600 dark:text-slate-400">{label}</td>
                <td className="px-4 py-2.5 font-mono text-xs text-slate-900 dark:text-slate-100">
                  {value}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <section className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          Matrice de compatibilité vérifiée
        </h2>
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Chaque état vient de la suite de conformité (<code className="font-mono">python3 -m engine.conformance.suite</code>),
          exécutée en sandbox sur des entrées générées. Rien n’est déclaré à la main.
        </p>
        <CompatibilityMatrix entries={matrix} />
      </section>

      <section className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          Limitations déclarées des connecteurs
        </h2>
        {languages.map((lang) => (
          <div key={lang.language_id} className="space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span className="font-medium text-slate-900 dark:text-slate-100">
                {lang.display_name}
              </span>
              <span className="font-mono text-xs text-amber-700 dark:text-amber-400">
                {lang.status} · conformité de l’ensemble du langage : {lang.conformance_verified ? 'oui' : 'non'}
              </span>
            </div>
            <ul className="list-disc pl-5 space-y-1 text-xs text-slate-600 dark:text-slate-400">
              {lang.limitations.map((lim) => (
                <li key={lim}>{lim}</li>
              ))}
            </ul>
          </div>
        ))}
      </section>
    </div>
  );
}
