import { useEffect, useState } from 'react';
import { CheckCircle2, FileCode2, Play, ShieldAlert } from 'lucide-react';
import { CodeSurface } from '../components/CodeSurface';
import { NoticeBanner } from '../components/StatusView';
import {
  fetchExampleIr,
  requestAnalysis,
  requestTranslationPreview,
  validateIrDocument,
} from '../lib/api';
import type { IRValidationResult, TranslationOutcome } from '../types/api';

const INITIAL_SAMPLE = `# Exemple de fichier expérimental (.ctdemo)
# Aucune traduction réelle n'est exécutée en Phase 0.
def add(a: int, b: int) -> int:
    return a + b
`;

export function TranslateView({ isDark }: { isDark: boolean }) {
  const [tab, setTab] = useState<'workspace' | 'ir'>('workspace');
  const [sourceLang, setSourceLang] = useState('python');
  const [targetLang, setTargetLang] = useState('typescript');
  const [filePath, setFilePath] = useState('examples/sample.py');
  const [sourceCode, setSourceCode] = useState(INITIAL_SAMPLE);
  const [busy, setBusy] = useState<'analyze' | 'preview' | 'ir' | null>(null);
  const [outcome, setOutcome] = useState<TranslationOutcome | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);

  const [irText, setIrText] = useState('');
  const [irResult, setIrResult] = useState<IRValidationResult | null>(null);

  useEffect(() => {
    void fetchExampleIr()
      .then((json) => setIrText(json))
      .catch(() => {
        setIrText('{\n  "schema_version": "0.1.0"\n}');
      });
  }, []);

  const handleAnalyze = async () => {
    setBusy('analyze');
    setRequestError(null);
    setOutcome(null);
    try {
      const res = await requestAnalysis({
        source_language: sourceLang,
        file_path: filePath,
        content: sourceCode,
      });
      setOutcome(res);
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Erreur d’analyse.');
    } finally {
      setBusy(null);
    }
  };

  const handlePreview = async () => {
    setBusy('preview');
    setRequestError(null);
    setOutcome(null);
    try {
      const res = await requestTranslationPreview({
        source_language: sourceLang,
        target_language: targetLang,
        file_path: filePath,
        content: sourceCode,
        use_ai: false,
      });
      setOutcome(res);
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Erreur de prévisualisation.');
    } finally {
      setBusy(null);
    }
  };

  const handleValidateIr = async () => {
    setBusy('ir');
    try {
      const res = await validateIrDocument(irText);
      setIrResult(res);
    } finally {
      setBusy(null);
    }
  };

  const monacoSourceLang =
    sourceLang === 'demo-exp' ? 'python' : sourceLang === 'typescript' ? 'typescript' : 'python';

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            Espace de traduction
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Intégration Monaco Editor et validateur de schéma IR v0.1.0 branché sur l’API locale.
          </p>
        </div>
        <div
          role="tablist"
          aria-label="Mode de l’espace"
          className="inline-flex items-center gap-1 rounded-lg bg-slate-200/70 dark:bg-slate-800 p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'workspace'}
            onClick={() => setTab('workspace')}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
              tab === 'workspace'
                ? 'bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Code source / cible
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'ir'}
            onClick={() => setTab('ir')}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
              tab === 'ir'
                ? 'bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Validateur IR v0.1.0
          </button>
        </div>
      </div>

      {tab === 'workspace' ? (
        <div className="space-y-5">
          <NoticeBanner
            tone="unavailable"
            title="Fonctionnalité de traduction non implémentée en Phase 0"
          >
            Les requêtes d’analyse et de prévisualisation appellent réellement{' '}
            <code className="font-mono">/api/v1/translation/*</code> et retournent un statut
            explicite <code className="font-mono">unavailable</code>. Aucun code traduit simulé
            n’est produit.
          </NoticeBanner>

          <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
              Source
              <select
                value={sourceLang}
                onChange={(e) => setSourceLang(e.target.value)}
                className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              >
                <option value="python">Python (non implémenté)</option>
                <option value="typescript">TypeScript (non implémenté)</option>
                <option value="demo-exp">demo-exp (expérimental)</option>
              </select>
            </label>

            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
              Cible
              <select
                value={targetLang}
                onChange={(e) => setTargetLang(e.target.value)}
                className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              >
                <option value="typescript">TypeScript (non implémenté)</option>
                <option value="python">Python (non implémenté)</option>
                <option value="rust">Rust (planifié)</option>
              </select>
            </label>

            <label className="flex min-w-[200px] flex-1 flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
              Chemin relatif
              <input
                type="text"
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
                className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 font-mono text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </label>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => void handleAnalyze()}
                className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3.5 py-2 text-sm font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0"
              >
                <FileCode2 className="h-4 w-4" aria-hidden="true" />
                {busy === 'analyze' ? 'Analyse en cours...' : 'Analyser'}
              </button>
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => void handlePreview()}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0"
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                {busy === 'preview' ? 'Exécution...' : 'Prévisualiser'}
              </button>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 text-xs text-slate-600 dark:text-slate-400">
                <span className="font-medium text-slate-900 dark:text-slate-100">Code source</span>
                <span className="font-mono">{filePath}</span>
              </div>
              <CodeSurface
                ariaLabel="Éditeur de code source"
                value={sourceCode}
                onChange={setSourceCode}
                language={monacoSourceLang}
                isDark={isDark}
                height="340px"
              />
            </div>

            <div className="flex flex-col overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 text-xs text-slate-600 dark:text-slate-400">
                <span className="font-medium text-slate-900 dark:text-slate-100">Sortie cible</span>
                <span className="font-mono">{targetLang} · indisponible</span>
              </div>
              <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
                <ShieldAlert className="h-6 w-6 text-slate-400 dark:text-slate-500 mb-3" aria-hidden="true" />
                <p className="text-sm font-medium text-slate-800 dark:text-slate-200">
                  Aucun code généré en Phase 0
                </p>
                <p className="mt-1 max-w-sm text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                  Le générateur de code cible sera activé après implémentation des connecteurs
                  Tree-sitter et validation de la suite de conformité.
                </p>
              </div>
            </div>
          </div>

          {requestError && (
            <NoticeBanner tone="unavailable" title="Requête refusée par l’API">
              {requestError}
            </NoticeBanner>
          )}

          {outcome && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  Réponse réelle de l’API
                </span>
                <span className="font-mono text-amber-700 dark:text-amber-400">
                  statut : {outcome.status}
                  {outcome.job_id ? ` · job ${outcome.job_id.slice(0, 8)}` : ''}
                </span>
              </div>
              <p className="text-sm text-slate-700 dark:text-slate-300">{outcome.message}</p>
              {outcome.diagnostics.length > 0 && (
                <ul className="space-y-1 pt-1 text-xs font-mono text-slate-500 dark:text-slate-400">
                  {outcome.diagnostics.map((d, idx) => (
                    <li key={`${d.code}-${idx}`}>
                      [{d.severity}] {d.code} — {d.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-600 dark:text-slate-400">
              Modifiez le document IR JSON ci-dessous (ex. changez{' '}
              <code className="font-mono">schema_version</code> ou dupliquez un identifiant) pour
              tester la validation serveur réelle.
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void fetchExampleIr().then((j) => setIrText(j))}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
              >
                Recharger l’exemple
              </button>
              <button
                type="button"
                disabled={busy === 'ir'}
                onClick={() => void handleValidateIr()}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50 whitespace-nowrap shrink-0"
              >
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                {busy === 'ir' ? 'Validation...' : 'Valider l’IR'}
              </button>
            </div>
          </div>

          <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
            <CodeSurface
              ariaLabel="Éditeur JSON IR"
              value={irText}
              onChange={setIrText}
              language="json"
              isDark={isDark}
              height="380px"
            />
          </div>

          {irResult && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span
                  className={`font-semibold ${
                    irResult.valid
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-red-700 dark:text-red-400'
                  }`}
                >
                  {irResult.valid
                    ? 'Document IR v0.1.0 valide'
                    : 'Document IR invalide'}
                </span>
                <span className="font-mono text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                  {irResult.summary.functions} fn · {irResult.summary.classes} classes ·{' '}
                  {irResult.summary.imports} imports · {irResult.summary.dependencies} deps
                </span>
              </div>
              {irResult.diagnostics.length === 0 ? (
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  Aucun diagnostic émis. Identifiants uniques, références cohérentes et version
                  de schéma vérifiés.
                </p>
              ) : (
                <ul className="space-y-1.5 font-mono text-xs">
                  {irResult.diagnostics.map((d, idx) => (
                    <li
                      key={`${d.code}-${idx}`}
                      className={
                        d.severity === 'error' || d.severity === 'fatal'
                          ? 'text-red-700 dark:text-red-400'
                          : 'text-amber-700 dark:text-amber-400'
                      }
                    >
                      [{d.severity}] {d.code} : {d.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
