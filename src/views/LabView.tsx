import { useEffect, useMemo, useState } from 'react';
import { Beaker, FlaskConical, Play, RotateCcw } from 'lucide-react';
import { CodeSurface } from '../components/CodeSurface';
import { Explanations } from '../components/Explanations';
import { LanguagePicker, type PickerOption } from '../components/LanguagePicker';
import { PipelineSteps } from '../components/Pipeline';
import { ErrorState, LoadingState, NoticeBanner } from '../components/StatusView';
import { TranslationInsight, type InsightRequest } from '../components/TranslationInsight';
import { ProvenanceChip } from '../components/Understand';
import { ValidationLauncher } from '../components/ValidationLauncher';
import { ValidationReport } from '../components/ValidationReport';
import { Badge, CARD, PageHeader, PRIMARY, SECONDARY } from '../components/ui';
import { fetchSandbox, requestTranslationPreview, validateSnippet } from '../lib/api';
import { hasDirection, targetsOf } from '../lib/compat';
import { pipelineSteps } from '../lib/explain';
import { LAB_EXAMPLES, type LabExample, TOPIC_LABEL } from '../lib/lab';
import { languageName, languageStyle } from '../lib/languages';
import { markDirection, markMilestone } from '../lib/progress';
import { useEngine } from '../lib/useEngine';
import type { TranslationOutcome } from '../types/api';
import type { CallCase, SandboxStatus, ValidationResponse } from '../types/validation';

/**
 * Laboratory: short demonstrations to change and translate with the real engine. Nothing runs in the
 * browser; behaviours are compared only in the existing sandbox, on request.
 */
export function LabView({ isDark }: { isDark: boolean }) {
  const engine = useEngine();
  const matrix = engine.data?.matrix ?? [];
  const [exampleId, setExampleId] = useState(LAB_EXAMPLES[0].id);
  const example = LAB_EXAMPLES.find((e) => e.id === exampleId) ?? LAB_EXAMPLES[0];
  const [code, setCode] = useState(example.code);
  const [target, setTarget] = useState(example.defaultTarget);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<TranslationOutcome | null>(null);
  const [snapshot, setSnapshot] = useState<InsightRequest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [validationRun, setValidationRun] = useState<AbortController | null>(null);

  useEffect(() => {
    void fetchSandbox().then(setSandbox).catch(() => setSandbox(null));
  }, []);
  useEffect(() => () => validationRun?.abort(), [validationRun]);

  const modified = code !== example.code;
  const targets = useMemo(() => targetsOf(matrix, example.source), [matrix, example.source]);
  const options: PickerOption[] = targets.map((id) => ({ id, available: true }));
  const known = !modified ? example.expected[target] : undefined;

  const reset = (next: LabExample, nextTarget = next.defaultTarget) => {
    setExampleId(next.id);
    setCode(next.code);
    setTarget(nextTarget);
    setOutcome(null);
    setSnapshot(null);
    setError(null);
    setValidation(null);
    setValidationError(null);
  };

  const translate = async () => {
    setBusy(true);
    setError(null);
    setOutcome(null);
    setValidation(null);
    const request = { source_language: example.source, target_language: target, file_path: example.path, content: code };
    try {
      const res = await requestTranslationPreview({ ...request, use_ai: false });
      setOutcome(res);
      setSnapshot(request);
      if (res.status === 'completed' && res.translated_code) markDirection(example.source, target);
      if (res.blocked) markMilestone('blocked_read');
      if (modified) markMilestone('lab_tried');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Traduction impossible.');
    } finally {
      setBusy(false);
    }
  };

  const compare = async (cases: CallCase[]) => {
    if (!snapshot) return;
    const controller = new AbortController();
    setValidationRun(controller);
    setValidation(null);
    setValidationError(null);
    try {
      setValidation(
        await validateSnippet({ source_language: snapshot.source_language, target_language: snapshot.target_language, content: snapshot.content, cases }, controller.signal)
      );
      markMilestone('sandbox_compared');
    } catch (err) {
      setValidationError(controller.signal.aborted ? 'Comparaison arrêtée : aucun résultat.' : err instanceof Error ? err.message : 'Comparaison impossible.');
    } finally {
      setValidationRun(null);
    }
  };

  if (engine.error) return <ErrorState message={engine.error} onRetry={engine.reload} />;
  if (!engine.data) return <LoadingState label="Lecture des sens disponibles…" />;

  const pairOk = hasDirection(matrix, example.source, target);
  const topics = [...new Set(LAB_EXAMPLES.map((e) => e.topic))];

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        eyebrow="Laboratoire"
        title="Expérimenter sur de petits exemples"
        description="Des démonstrations courtes, séparées de vos projets. Modifiez-les, changez de cible, traduisez : c’est le vrai moteur qui répond. Rien n’est exécuté dans le navigateur ; la comparaison des comportements passe par la sandbox."
      />

      <div className="grid gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
        <label className="block space-y-1 text-xs font-semibold text-muted lg:hidden">
          Exemple
          <select
            value={example.id}
            onChange={(e) => reset(LAB_EXAMPLES.find((x) => x.id === e.target.value) ?? example)}
            className="block w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm font-normal text-ink"
          >
            {topics.map((topic) => (
              <optgroup key={topic} label={TOPIC_LABEL[topic]}>
                {LAB_EXAMPLES.filter((e) => e.topic === topic).map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.title} · {languageName(e.source)}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
        <nav aria-label="Exemples du laboratoire" className="hidden space-y-4 lg:block">
          {topics.map((topic) => (
            <div key={topic} className="space-y-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">{TOPIC_LABEL[topic]}</p>
              <ul className="space-y-1">
                {LAB_EXAMPLES.filter((e) => e.topic === topic).map((e) => (
                  <li key={e.id}>
                    <button
                      type="button"
                      aria-current={e.id === example.id ? 'true' : undefined}
                      onClick={() => reset(e)}
                      className={`w-full rounded-xl border px-3 py-2 text-left text-sm transition-colors ${
                        e.id === example.id ? 'border-violet-400 bg-violet-500/10 text-ink' : 'border-line bg-surface text-ink hover:border-violet-300'
                      }`}
                    >
                      <span className="block font-medium">{e.title}</span>
                      <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                        {languageName(e.source)} · {e.level}
                        {e.refused && <Badge tone="warn">refus</Badge>}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className="min-w-0 space-y-5">
          <section data-demo-id="lab-exemple" className={`${CARD} space-y-4 p-4 sm:p-5`} aria-labelledby="lab-title">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="transform">
                    <Beaker className="h-3 w-3" aria-hidden="true" />
                    Démonstration
                  </Badge>
                  <Badge tone="muted">Niveau indicatif : {example.level}</Badge>
                  {modified && <Badge tone="accent">Modifié</Badge>}
                </div>
                <h2 id="lab-title" className="text-lg font-semibold text-ink">
                  {example.title}
                </h2>
                <p className="text-sm text-muted">
                  <span className="font-medium text-ink">Objectif : </span>
                  {example.objective}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-start gap-2 text-sm text-ink">
              <ProvenanceChip provenance="pedagogy" />
              <span className="min-w-0 flex-1">{example.explanation}</span>
            </div>

            <LanguagePicker
              label={`Depuis ${languageName(example.source)}, traduire vers`}
              options={options}
              value={target}
              onChange={(t) => {
                setTarget(t);
                setOutcome(null);
                setSnapshot(null);
              }}
            />

            <div className="rounded-xl border border-line bg-raised/50 p-3 text-xs">
              <p className="mb-1 font-semibold text-muted">Ce que le moteur donne pour cet exemple</p>
              {known ? (
                <p className="flex flex-wrap items-start gap-2 text-ink">
                  <ProvenanceChip provenance="engine" />
                  <span className="min-w-0 flex-1">
                    Vers {languageName(target)} : {known.status === 'completed' ? 'traduit' : 'refusé'}
                    {known.codes.length ? `, avec ${known.codes.length > 1 ? 'les diagnostics' : 'le diagnostic'} ${known.codes.join(', ')}` : ', sans avertissement'}.
                    {' '}
                    <span className="text-muted">Résultat de l’exemple non modifié, revérifié par les tests du projet.</span>
                  </span>
                </p>
              ) : (
                <p className="text-muted">
                  {modified ? 'Code modifié : seul le moteur peut dire ce qu’il en fait. Traduisez pour le savoir.' : 'Pas de résultat enregistré pour cette cible : traduisez pour le savoir.'}
                </p>
              )}
            </div>
          </section>

          <div className={`${CARD} overflow-hidden`}>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2 text-xs text-muted">
              <span className="font-semibold text-ink">
                Source · {languageName(example.source)} <span className="font-mono font-normal text-muted">{example.path}</span>
              </span>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => reset(example, target)} disabled={!modified} className={`${SECONDARY} px-2.5 py-1 text-xs`}>
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  Restaurer l’exemple
                </button>
                <button type="button" data-demo-id="lab-traduire" onClick={() => void translate()} disabled={busy || !pairOk} className={`${PRIMARY} px-3 py-1 text-xs`}>
                  {example.refused ? <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
                  {busy ? 'Traduction…' : 'Traduire'}
                </button>
              </div>
            </div>
            <CodeSurface ariaLabel="Code de l’exemple (modifiable)" value={code} onChange={setCode} language={languageStyle(example.source).monaco} isDark={isDark} height="260px" />
          </div>
          <p className="text-[11px] text-muted">
            Chaque traduction du laboratoire est une vraie traduction du moteur : elle figure dans l’historique, sous le nom de fichier {example.path}.
          </p>

          {(busy || outcome) && <PipelineSteps steps={pipelineSteps(outcome, 'translate')} running={busy} />}
          {error && <NoticeBanner tone="unavailable" title="Requête refusée par l’API">{error}</NoticeBanner>}

          {outcome && snapshot && (
            <section data-demo-id="lab-resultat" className={`${CARD} space-y-4 p-4 sm:p-5`} aria-labelledby="lab-result">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 id="lab-result" className="text-sm font-semibold text-ink">
                  Résultat · {languageName(snapshot.source_language)} → {languageName(snapshot.target_language)}
                </h2>
                <span className="font-mono text-[11px] text-muted">statut : {outcome.status}</span>
              </div>
              <p className="text-sm text-ink">{outcome.message}</p>
              <Explanations diagnostics={outcome.diagnostics} blocked={Boolean(outcome.blocked)} languages={{ source: snapshot.source_language, target: snapshot.target_language }} />
              {(outcome.ir_module || outcome.translated_code) && (
                <TranslationInsight key={`${outcome.job_id ?? ''}`} request={snapshot} outcome={outcome} isDark={isDark} />
              )}
            </section>
          )}

          {outcome?.status === 'completed' && outcome.translated_code && sandbox && snapshot && (
            <section className={`${CARD} space-y-4 p-4 sm:p-5`}>
              <div>
                <h2 className="text-sm font-semibold text-ink">Comparer les comportements (sandbox)</h2>
                <p className="mt-0.5 text-xs text-muted">
                  La source et la cible s’exécutent dans la sandbox existante avec les mêmes appels. Des résultats identiques ne prouvent pas l’équivalence sur toutes les entrées.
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
                example={example.call ? JSON.stringify([example.call]) : '[]'}
                onStart={(cases) => void compare(cases)}
                onCancel={() => validationRun?.abort()}
              />
              {validationError && <NoticeBanner tone="unavailable" title="Comparaison non effectuée">{validationError}</NoticeBanner>}
              {validation?.report && <ValidationReport report={validation.report} markdown={validation.markdown} />}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
