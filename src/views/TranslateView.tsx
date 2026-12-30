import { useEffect, useMemo, useState } from 'react';
import { ArrowLeftRight, Check, CheckCircle2, Copy, FileCode2, FlaskConical, Play, RotateCcw, ShieldAlert } from 'lucide-react';
import { CodeSurface } from '../components/CodeSurface';
import { ErrorState, LoadingState, NoticeBanner } from '../components/StatusView';
import { LanguagePicker, type PickerOption } from '../components/LanguagePicker';
import { PipelineSteps } from '../components/Pipeline';
import { Explanations } from '../components/Explanations';
import { TranslationInsight, type InsightRequest } from '../components/TranslationInsight';
import { Badge, CARD, PageHeader, PRIMARY, SECONDARY } from '../components/ui';
import {
  fetchExampleIr,
  fetchSandbox,
  requestAnalysis,
  requestTranslationPreview,
  validateIrDocument,
  validateSnippet,
} from '../lib/api';
import { ValidationLauncher } from '../components/ValidationLauncher';
import { ValidationReport } from '../components/ValidationReport';
import type { CallCase, SandboxStatus, ValidationResponse } from '../types/validation';
import type { IRValidationResult, NavTarget, TranslationOutcome } from '../types/api';
import { availableDirections, directionLabel, hasDirection, targetsOf, unavailableReason } from '../lib/compat';
import { pipelineSteps } from '../lib/explain';
import { languageName, languageStyle } from '../lib/languages';
import { BLOCKED_SAMPLE, defaultPath, sampleFor } from '../lib/samples';
import { scopeOfDirection } from '../lib/scope';
import { markDirection, markMilestone } from '../lib/progress';
import { useEngine } from '../lib/useEngine';

const DEFAULT = { source: 'python', target: 'typescript' };

export function TranslateView({ isDark, initial }: { isDark: boolean; initial?: NavTarget | null }) {
  const engine = useEngine();
  const matrix = engine.data?.matrix ?? [];
  const languages = engine.data?.languages ?? [];

  const start = { source: initial?.source ?? DEFAULT.source, target: initial?.target ?? DEFAULT.target };
  const startSample = sampleFor(start.source, start.target);
  const [tab, setTab] = useState<'workspace' | 'ir'>('workspace');
  const [sourceLang, setSourceLang] = useState(start.source);
  const [targetLang, setTargetLang] = useState(start.target);
  const [filePath, setFilePath] = useState(startSample?.path ?? defaultPath(start.source));
  const [sourceCode, setSourceCode] = useState(startSample?.code ?? '');
  const [busy, setBusy] = useState<'analyze' | 'preview' | 'ir' | null>(null);
  const [lastMode, setLastMode] = useState<'translate' | 'analyze'>('translate');
  const [outcome, setOutcome] = useState<TranslationOutcome | null>(null);
  /** The exact request behind `outcome`: the comparison shows that source, even if the editor changed since. */
  const [snapshot, setSnapshot] = useState<InsightRequest | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [showIrJson, setShowIrJson] = useState(false);
  const [copied, setCopied] = useState(false);

  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [validationRun, setValidationRun] = useState<AbortController | null>(null);

  useEffect(() => {
    void fetchSandbox().then(setSandbox).catch(() => setSandbox(null));
  }, []);

  // A report describes one translation: it disappears with it.
  useEffect(() => {
    setValidation(null);
    setValidationError(null);
  }, [outcome, sourceCode]);

  useEffect(() => () => validationRun?.abort(), [validationRun]);

  const [irText, setIrText] = useState('');
  const [irResult, setIrResult] = useState<IRValidationResult | null>(null);

  useEffect(() => {
    void fetchExampleIr()
      .then((json) => setIrText(json))
      .catch(() => {
        setIrText('{\n  "schema_version": "0.3.0"\n}');
      });
  }, []);

  // Once the matrix is known, an impossible starting pair falls back to an existing one.
  useEffect(() => {
    if (!matrix.length || hasDirection(matrix, sourceLang, targetLang)) return;
    const targets = targetsOf(matrix, sourceLang);
    const next = targets.length ? { source: sourceLang, target: targets[0] } : DEFAULT;
    setSourceLang(next.source);
    setTargetLang(next.target);
    const sample = sampleFor(next.source, next.target);
    if (sample) {
      setSourceCode(sample.code);
      setFilePath(sample.path);
    }
    // Only when the matrix arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matrix.length]);

  const extensions = useMemo(() => new Map(languages.map((l) => [l.language_id, l.file_extensions])), [languages]);
  const directions = useMemo(() => availableDirections(matrix), [matrix]);
  const sourceOptions: PickerOption[] = useMemo(() => {
    const sources = [...new Set(directions.map((d) => d.source))];
    return sources.map((id) => ({ id, available: true, extensions: extensions.get(id) }));
  }, [directions, extensions]);
  const targetOptions: PickerOption[] = useMemo(() => {
    const targets = [...new Set(directions.map((d) => d.target))];
    return targets.map((id) => ({
      id,
      available: hasDirection(matrix, sourceLang, id),
      reason: unavailableReason(matrix, sourceLang, id),
      extensions: extensions.get(id),
    }));
  }, [directions, matrix, sourceLang, extensions]);

  const canSwap = hasDirection(matrix, targetLang, sourceLang);
  const pairOk = hasDirection(matrix, sourceLang, targetLang);
  const currentSample = sampleFor(sourceLang, targetLang);
  const untouched = (code: string) =>
    code.trim() === '' || directions.some((d) => sampleFor(d.source, d.target)?.code === code) || code === BLOCKED_SAMPLE.code;

  const clearResult = () => {
    setOutcome(null);
    setSnapshot(null);
    setRequestError(null);
    setShowIrJson(false);
  };

  const choosePair = (source: string, target: string) => {
    setSourceLang(source);
    setTargetLang(target);
    // An example follows the pair; code the person typed stays.
    if (untouched(sourceCode)) {
      const sample = sampleFor(source, target);
      setSourceCode(sample?.code ?? '');
      setFilePath(sample?.path ?? defaultPath(source, extensions.get(source)));
    } else if (source !== sourceLang) {
      setFilePath(defaultPath(source, extensions.get(source)));
    }
    clearResult();
  };

  const handleSourceChange = (source: string) => {
    const targets = targetsOf(matrix, source);
    choosePair(source, targets.includes(targetLang) ? targetLang : targets[0] ?? targetLang);
  };

  const handleSwapDirection = () => {
    if (!canSwap) return;
    const translated = outcome?.translated_code;
    setSourceLang(targetLang);
    setTargetLang(sourceLang);
    if (translated) {
      setSourceCode(translated);
      setFilePath(defaultPath(targetLang, extensions.get(targetLang)));
    } else {
      const sample = sampleFor(targetLang, sourceLang);
      setSourceCode(sample?.code ?? '');
      setFilePath(sample?.path ?? defaultPath(targetLang, extensions.get(targetLang)));
    }
    clearResult();
  };

  const loadSample = (sample: { path: string; code: string } | null, pair?: { source: string; target: string }) => {
    if (!sample) return;
    if (pair) {
      setSourceLang(pair.source);
      setTargetLang(pair.target);
    }
    setSourceCode(sample.code);
    setFilePath(sample.path);
    clearResult();
  };

  const handleAnalyze = async () => {
    setBusy('analyze');
    setLastMode('analyze');
    clearResult();
    try {
      setOutcome(await requestAnalysis({ source_language: sourceLang, file_path: filePath, content: sourceCode }));
      setSnapshot({ source_language: sourceLang, target_language: targetLang, file_path: filePath, content: sourceCode });
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Erreur d’analyse.');
    } finally {
      setBusy(null);
    }
  };

  const handleTranslate = async () => {
    setBusy('preview');
    setLastMode('translate');
    clearResult();
    setCopied(false);
    try {
      const res = await requestTranslationPreview({
        source_language: sourceLang,
        target_language: targetLang,
        file_path: filePath,
        content: sourceCode,
        use_ai: false,
      });
      setOutcome(res);
      setSnapshot({ source_language: sourceLang, target_language: targetLang, file_path: filePath, content: sourceCode });
      if (res.status === 'completed' && res.translated_code) markDirection(sourceLang, targetLang);
      if (res.blocked) markMilestone('blocked_read');
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Erreur de traduction.');
    } finally {
      setBusy(null);
    }
  };

  const handleCopyOutput = async () => {
    if (!outcome?.translated_code) return;
    await navigator.clipboard.writeText(outcome.translated_code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  const handleValidation = async (cases: CallCase[]) => {
    const controller = new AbortController();
    setValidationRun(controller);
    setValidation(null);
    setValidationError(null);
    try {
      setValidation(
        await validateSnippet({ source_language: sourceLang, target_language: targetLang, content: sourceCode, cases }, controller.signal)
      );
      markMilestone('sandbox_compared');
    } catch (err) {
      setValidationError(
        controller.signal.aborted ? 'Validation arrêtée : aucun résultat.' : err instanceof Error ? err.message : 'Validation impossible.'
      );
    } finally {
      setValidationRun(null);
    }
  };

  const handleValidateIr = async () => {
    setBusy('ir');
    try {
      setIrResult(await validateIrDocument(irText));
    } finally {
      setBusy(null);
    }
  };

  if (engine.error) return <ErrorState message={engine.error} onRetry={engine.reload} />;
  if (!engine.data) return <LoadingState label="Lecture des sens disponibles…" />;

  const steps = pipelineSteps(outcome, lastMode);
  const scope = scopeOfDirection(sourceLang, targetLang);
  const targets = targetsOf(matrix, sourceLang);
  const tabClass = (active: boolean) =>
    `rounded-lg px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap ${
      active ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink'
    }`;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        eyebrow="Traduire"
        title="Espace de traduction"
        description="Choisissez un sens, collez votre code, et suivez chaque étape du moteur : analyse, IR, génération, vérification par l’outil de la cible. Sans IA."
        actions={
          <div role="tablist" aria-label="Mode de l’espace" className="inline-flex items-center gap-1 rounded-xl bg-raised p-1">
            <button type="button" role="tab" aria-selected={tab === 'workspace'} onClick={() => setTab('workspace')} className={tabClass(tab === 'workspace')}>
              Traducteur
            </button>
            <button type="button" role="tab" aria-selected={tab === 'ir'} onClick={() => setTab('ir')} className={tabClass(tab === 'ir')}>
              Validateur IR v0.3.0
            </button>
          </div>
        }
      />

      {tab === 'workspace' ? (
        <div className="space-y-5">
          <section data-demo-id="sens-traduction" className={`${CARD} space-y-4 p-4 sm:p-5`} aria-label="Sens de traduction">
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] lg:items-start">
              <LanguagePicker label="Depuis" options={sourceOptions} value={sourceLang} onChange={handleSourceChange} />
              <button
                type="button"
                onClick={handleSwapDirection}
                disabled={!canSwap}
                title={canSwap ? 'Inverser la direction' : `Pas de sens ${directionLabel(targetLang, sourceLang)} dans le moteur`}
                aria-label="Inverser la direction de traduction"
                className="mx-auto grid h-10 w-10 place-items-center self-center rounded-full border border-line bg-surface text-muted transition-colors hover:border-indigo-400 hover:text-accent disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ArrowLeftRight className="h-4 w-4" aria-hidden="true" />
              </button>
              <LanguagePicker
                label="Vers"
                options={targetOptions}
                value={targetLang}
                onChange={(t) => choosePair(sourceLang, t)}
                note={
                  targets.length
                    ? `Depuis ${languageName(sourceLang)}, le moteur traduit vers : ${targets.map(languageName).join(', ')}. Les autres cibles n’ont pas encore de connecteur depuis ce langage.`
                    : undefined
                }
              />
            </div>
            <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-muted">
              <Badge tone="warn">Expérimental</Badge>
              <span className="font-semibold text-ink">{directionLabel(sourceLang, targetLang)}</span>
              {scope && <span className="min-w-0 basis-full leading-relaxed sm:basis-auto sm:flex-1">{scope}</span>}
            </div>
          </section>

          <div className="flex flex-wrap items-end gap-3">
            <label className="flex min-w-[200px] flex-1 flex-col gap-1 text-xs font-medium text-muted">
              Nom du fichier (chemin relatif)
              <input
                type="text"
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
                className="rounded-xl border border-line bg-surface px-3 py-2 font-mono text-xs text-ink focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </label>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" data-demo-id="exemple-sens" onClick={() => loadSample(currentSample)} disabled={!currentSample} className={`${SECONDARY} px-3`}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                Exemple de ce sens
              </button>
              <button
                type="button"
                onClick={() => loadSample(BLOCKED_SAMPLE, { source: 'python', target: 'typescript' })}
                data-demo-id="exemple-refuse"
                disabled={!hasDirection(matrix, 'python', 'typescript')}
                className={`${SECONDARY} px-3`}
                title="Un code hors du sous-ensemble : le moteur le refuse et explique pourquoi"
              >
                <FlaskConical className="h-4 w-4" aria-hidden="true" />
                Exemple refusé
              </button>
              <button type="button" disabled={busy !== null} onClick={() => void handleAnalyze()} className={`${SECONDARY} px-3`}>
                <FileCode2 className="h-4 w-4" aria-hidden="true" />
                {busy === 'analyze' ? 'Analyse…' : 'Analyser seulement'}
              </button>
              <button type="button" data-demo-id="bouton-traduire" disabled={busy !== null || !pairOk} onClick={() => void handleTranslate()} className={PRIMARY}>
                <Play className="h-4 w-4" aria-hidden="true" />
                {busy === 'preview' ? 'Traduction…' : 'Traduire'}
              </button>
            </div>
          </div>

          {(busy === 'preview' || busy === 'analyze' || outcome) && <PipelineSteps steps={steps} running={busy === 'preview' || busy === 'analyze'} />}

          <div className="grid gap-4 lg:grid-cols-2">
            <div data-demo-id="panneau-source" className={`${CARD} overflow-hidden`}>
              <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2.5 text-xs text-muted">
                <span className="font-semibold text-ink">Avant · {languageName(sourceLang)}</span>
                <span className="truncate font-mono">{filePath}</span>
              </div>
              <CodeSurface
                ariaLabel="Éditeur de code source"
                value={sourceCode}
                onChange={setSourceCode}
                language={languageStyle(sourceLang).monaco}
                isDark={isDark}
                height="380px"
              />
            </div>

            <div data-demo-id="panneau-cible" className={`${CARD} flex flex-col overflow-hidden`}>
              <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2 text-xs text-muted">
                <span className="font-semibold text-ink">Après · {languageName(targetLang)}</span>
                <div className="flex items-center gap-2">
                  {outcome?.validation && (
                    <span data-demo-id="badge-compilation" title={outcome.validation.message}>
                      {outcome.validation.syntax_valid === null ? (
                        <Badge tone="warn">compilation non vérifiée</Badge>
                      ) : outcome.validation.syntax_valid ? (
                        <Badge tone="success">
                          <Check className="h-3 w-3" aria-hidden="true" />
                          compilation : ok{outcome.validation.metadata?.isolation === 'none' ? ' (hors sandbox)' : ''}
                        </Badge>
                      ) : (
                        <Badge tone="danger">compilation : échec</Badge>
                      )}
                    </span>
                  )}
                  {outcome?.translated_code && (
                    <button
                      type="button"
                      onClick={() => void handleCopyOutput()}
                      className="inline-flex items-center gap-1 rounded-lg border border-line px-2 py-0.5 text-[11px] text-ink hover:bg-raised"
                    >
                      {copied ? <Check className="h-3 w-3" aria-hidden="true" /> : <Copy className="h-3 w-3" aria-hidden="true" />}
                      {copied ? 'Copié' : 'Copier'}
                    </button>
                  )}
                </div>
              </div>
              {outcome?.translated_code ? (
                <CodeSurface
                  ariaLabel="Code cible généré"
                  value={outcome.translated_code}
                  language={languageStyle(targetLang).monaco}
                  isDark={isDark}
                  readOnly
                  height="380px"
                />
              ) : (
                <div data-demo-id={outcome?.blocked ? 'traduction-refusee' : undefined} className="flex min-h-[380px] flex-1 flex-col items-center justify-center p-8 text-center">
                  <ShieldAlert className={`mb-3 h-7 w-7 ${outcome?.blocked ? 'text-transform' : 'text-muted'}`} aria-hidden="true" />
                  <p className="text-sm font-semibold text-ink">
                    {outcome?.blocked ? 'Traduction refusée, volontairement' : lastMode === 'analyze' && outcome ? 'Analyse seule : pas de code cible' : 'Le code traduit apparaîtra ici'}
                  </p>
                  <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted">
                    {outcome?.blocked
                      ? 'Des constructions hors du sous-ensemble, ou des erreurs de syntaxe, ont été détectées. Aucune approximation n’a été générée : l’explication est juste en dessous.'
                      : 'Cliquez sur « Traduire » : source → IR → cible, puis vérification par l’outil du langage cible.'}
                  </p>
                </div>
              )}
            </div>
          </div>

          {requestError && (
            <NoticeBanner tone="unavailable" title="Requête refusée par l’API">
              {requestError}
            </NoticeBanner>
          )}

          {outcome && (
            <section data-demo-id="comprendre-resultat" className={`${CARD} space-y-4 p-4 sm:p-5`} aria-labelledby="explain-title">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 id="explain-title" className="text-sm font-semibold text-ink">Comprendre le résultat</h2>
                <span className="font-mono text-[11px] text-muted">
                  statut : {outcome.status}
                  {outcome.parser_backend ? ` · ${outcome.parser_backend}` : ''}
                  {outcome.ai_used === false ? ' · IA : non' : ''}
                </span>
              </div>
              <p className="text-sm text-ink">{outcome.message}</p>
              {outcome.validation && (outcome.validation.syntax_valid !== true || outcome.validation.metadata?.isolation === 'none') && (
                <p className={`text-xs ${outcome.validation.syntax_valid === false ? 'text-danger' : 'text-warn'}`}>{outcome.validation.message}</p>
              )}
              <Explanations
                diagnostics={outcome.diagnostics}
                blocked={Boolean(outcome.blocked)}
                languages={{ source: snapshot?.source_language ?? sourceLang, target: lastMode === 'translate' ? snapshot?.target_language : undefined }}
              />

              {outcome.diagnostics.length > 0 && (
                <details className="text-xs">
                  <summary className="cursor-pointer font-medium text-muted hover:text-ink">Diagnostics bruts ({outcome.diagnostics.length})</summary>
                  <ul className="mt-2 space-y-1.5 font-mono">
                    {outcome.diagnostics.map((d, idx) => (
                      <li
                        key={`${d.code}-${idx}`}
                        className={d.severity === 'error' || d.severity === 'fatal' ? 'text-danger' : d.severity === 'warning' ? 'text-warn' : 'text-muted'}
                      >
                        [{d.severity}] {d.code}
                        {d.location ? ` (L${d.location.start.line}:${d.location.start.column})` : ''} : {d.message}
                      </li>
                    ))}
                  </ul>
                </details>
              )}

              {outcome.ir_module && (
                <div className="border-t border-line pt-3">
                  <button
                    type="button"
                    onClick={() => {
                      setShowIrJson((prev) => !prev);
                      markMilestone('ir_seen');
                    }}
                    aria-expanded={showIrJson}
                    className="text-xs font-medium text-transform hover:underline"
                  >
                    {showIrJson ? 'Masquer l’IR v0.3.0 produite' : 'Afficher l’IR v0.3.0 produite (la représentation intermédiaire)'}
                  </button>
                  {showIrJson && (
                    <pre className="mt-2 max-h-64 overflow-auto rounded-xl border border-line bg-raised p-3 font-mono text-[11px] leading-5 text-ink">
                      {JSON.stringify(outcome.ir_module, null, 2)}
                    </pre>
                  )}
                </div>
              )}
            </section>
          )}

          {outcome && snapshot && (outcome.ir_module || outcome.translated_code) && (
            <section data-demo-id="comprendre-transformation" className={`${CARD} space-y-4 p-4 sm:p-5`} aria-labelledby="insight-title">
              <div>
                <h2 id="insight-title" className="text-sm font-semibold text-ink">Comprendre la transformation</h2>
                <p className="mt-0.5 text-xs text-muted">
                  Ce que devient chaque partie du code, d’après ce que le moteur a réellement écrit, et la représentation intermédiaire
                  qu’il a construite. Rien n’est relié par simple numéro de ligne.
                </p>
              </div>
              <TranslationInsight key={`${outcome.job_id ?? ''}-${snapshot.content.length}-${lastMode}`} request={snapshot} outcome={outcome} isDark={isDark} />
            </section>
          )}

          {outcome?.status === 'completed' && outcome.translated_code && sandbox && (
            <section data-demo-id="comparer-comportements" className={`${CARD} space-y-4 p-4 sm:p-5`}>
              <div>
                <h2 className="text-sm font-semibold text-ink">Comparer les comportements</h2>
                <p className="mt-0.5 text-xs text-muted">
                  La source et la cible s’exécutent dans la sandbox avec les mêmes appels ; le rapport compare leurs résultats. Des tests
                  réussis ne prouvent pas l’équivalence sur toutes les entrées.
                </p>
              </div>
              {!sandbox.available && (
                <NoticeBanner tone="unavailable" title="Exécution refusée : aucune sandbox sécurisée sur cette machine">
                  {sandbox.backends[0]?.reason}
                </NoticeBanner>
              )}
              <ValidationLauncher
                available={sandbox.available}
                running={validationRun !== null}
                step="Exécution dans la sandbox…"
                example='[{"function": "hypotenuse", "args": [3, 4]}]'
                onStart={(cases) => void handleValidation(cases)}
                onCancel={() => validationRun?.abort()}
              />
              {validationError && <NoticeBanner tone="unavailable" title="Validation non effectuée">{validationError}</NoticeBanner>}
              {validation?.report && <ValidationReport report={validation.report} markdown={validation.markdown} />}
            </section>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-2xl text-sm text-muted">
              L’IR est la représentation intermédiaire entre deux langages. Les documents IR v0.1.0 et v0.2.0 sont automatiquement migrés
              vers v0.3.0 avant validation par le moteur Python.
            </p>
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => void fetchExampleIr().then((j) => setIrText(j))} className={`${SECONDARY} px-3 text-xs`}>
                Recharger l’exemple
              </button>
              <button type="button" disabled={busy === 'ir'} onClick={() => void handleValidateIr()} className={`${PRIMARY} px-3 text-xs`}>
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                {busy === 'ir' ? 'Validation…' : 'Valider l’IR'}
              </button>
            </div>
          </div>

          <div className={`${CARD} overflow-hidden`}>
            <CodeSurface ariaLabel="Éditeur JSON IR" value={irText} onChange={setIrText} language="json" isDark={isDark} height="380px" />
          </div>

          {irResult && (
            <div className={`${CARD} space-y-3 p-4`}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className={`font-semibold ${irResult.valid ? 'text-success' : 'text-danger'}`}>
                  {irResult.valid ? `✓ Document IR v${irResult.schema_version} valide` : '✗ Document IR invalide'}
                </span>
                <span className="font-mono text-xs tabular-nums text-muted">
                  {irResult.summary.functions} fn · {irResult.summary.classes} classes · {irResult.summary.imports} imports ·{' '}
                  {irResult.summary.dependencies} deps
                </span>
              </div>
              {irResult.diagnostics.length === 0 ? (
                <p className="text-xs text-muted">
                  Aucun diagnostic émis. Identifiants uniques, références cohérentes et version de schéma vérifiés.
                </p>
              ) : (
                <ul className="space-y-1.5 font-mono text-xs">
                  {irResult.diagnostics.map((d, idx) => (
                    <li key={`${d.code}-${idx}`} className={d.severity === 'error' || d.severity === 'fatal' ? 'text-danger' : 'text-warn'}>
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
