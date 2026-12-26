import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Download } from 'lucide-react';
import { AssistancePanel } from '../components/AssistancePanel';
import { DependencyGraph } from '../components/DependencyGraph';
import { ErrorState, LoadingState, NoticeBanner } from '../components/StatusView';
import { CARD, DataTable, Mono, PRIMARY, SECONDARY, Section, TONE } from '../components/ui';
import { ValidationLauncher } from '../components/ValidationLauncher';
import { ValidationReport } from '../components/ValidationReport';
import {
  analyzeProject,
  cancelProject,
  exportProject,
  exportZipUrl,
  fetchComparison,
  fetchDiff,
  fetchOverview,
  fetchProgress,
  fetchReport,
  fetchSandbox,
  fetchValidation,
  fetchValidationProgress,
  translateProject,
  validateProject,
} from '../lib/api';
import type { DiagnosticItem } from '../types/api';
import type {
  ComparisonResult,
  ExternalDependencyInfo,
  FileDiff,
  ProjectOverview,
  TargetLanguage,
  TranslationProgress,
} from '../types/project';
import type { SandboxStatus, ValidationResponse } from '../types/validation';

type Tab = 'tree' | 'graph' | 'analysis' | 'translation' | 'assistance' | 'comparison' | 'validation' | 'export';

const TABS: Array<{ id: Tab; label: string }> = [
  { id: 'analysis', label: 'Analyse' },
  { id: 'tree', label: 'Arborescence' },
  { id: 'graph', label: 'Dépendances' },
  { id: 'translation', label: 'Traduction' },
  { id: 'assistance', label: 'Assistance IA' },
  { id: 'comparison', label: 'Comparaison' },
  { id: 'validation', label: 'Validation' },
  { id: 'export', label: 'Export' },
];
const LANGUAGE: Record<string, string> = {
  python: 'Python', typescript: 'TypeScript', javascript: 'JavaScript', java: 'Java', cpp: 'C++', c: 'C', rust: 'Rust', ruby: 'Ruby', perl: 'Perl', kotlin: 'Kotlin', php: 'PHP', r: 'R', matlab: 'MATLAB', csharp: 'C#',
};
const STATUS: Record<string, { label: string; tone: 'ok' | 'warn' | 'bad' | 'muted' }> = {
  translatable: { label: 'Traduisible', tone: 'ok' },
  translated: { label: 'Traduit', tone: 'ok' },
  ai_translated: { label: 'Traduit, avec du code d’IA', tone: 'warn' },
  depends_on_blocked: { label: 'Dépend d’un module bloqué', tone: 'warn' },
  incomplete: { label: 'Dépend d’un module bloqué', tone: 'warn' },
  blocked: { label: 'Bloqué', tone: 'bad' },
  invalid: { label: 'Rejeté par la validation', tone: 'bad' },
  unsupported_language: { label: 'Langage non pris en charge', tone: 'warn' },
  unsupported: { label: 'Langage non pris en charge', tone: 'warn' },
  already_target: { label: 'Déjà dans le langage cible', tone: 'muted' },
  copied: { label: 'Copié', tone: 'muted' },
  replaced: { label: 'Configuration remplacée', tone: 'muted' },
  merged: { label: 'En-tête intégré aux modules', tone: 'muted' },
  excluded: { label: 'Exclu', tone: 'muted' },
  generated: { label: 'Généré', tone: 'muted' },
};
const DEPENDENCY: Record<ExternalDependencyInfo['status'], { label: string; tone: keyof typeof TONE }> = {
  replaced: { label: 'Remplacée', tone: 'ok' },
  partial: { label: 'Partielle, à traiter', tone: 'bad' },
  unresolved: { label: 'Sans équivalent démontré', tone: 'bad' },
  unused: { label: 'Déclarée, non importée', tone: 'muted' },
};
const CHANGE = { added: 'Ajouté', removed: 'Supprimé', modified: 'Modifié', unchanged: 'Inchangé' };

const message = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

function StatusText({ status }: { status: string }) {
  const item = STATUS[status] ?? { label: status, tone: 'muted' as const };
  return <span className={`text-xs font-medium ${TONE[item.tone]}`}>{item.label}</span>;
}

function Diagnostics({ items }: { items: DiagnosticItem[] }) {
  return (
    <ul className="space-y-2">
      {items.map((d, i) => (
        <li key={i} className="text-sm">
          <span className={`mr-2 text-xs font-semibold ${d.severity === 'warning' ? TONE.warn : d.severity === 'info' ? TONE.muted : TONE.bad}`}>
            {d.severity === 'warning' ? 'Avertissement' : d.severity === 'info' ? 'Information' : 'Bloquant'}
            {d.location ? `, ligne ${d.location.start.line}` : ''}
          </span>
          <span className="text-slate-700 dark:text-slate-300">{d.message}</span>
          {d.hint && <span className="block text-xs text-slate-500 dark:text-slate-400">{d.hint}</span>}
        </li>
      ))}
    </ul>
  );
}

function FileDiagnostics({ files }: { files: Array<{ path: string; status: string; diagnostics: DiagnosticItem[] }> }) {
  const first = ['blocked', 'invalid', 'incomplete', 'depends_on_blocked'];
  const rank = (status: string) => (first.includes(status) ? first.indexOf(status) : first.length);
  const shown = files
    .filter((f) => f.diagnostics.length > 0)
    .sort((a, b) => rank(a.status) - rank(b.status));
  if (shown.length === 0) return <p className="text-sm text-slate-500 dark:text-slate-400">Aucun diagnostic.</p>;
  return (
    <div className={`divide-y divide-slate-100 dark:divide-slate-800 ${CARD}`}>
      {shown.map((file) => (
        <details key={file.path} open={file.status === 'blocked' || file.status === 'invalid'} className="px-4 py-3">
          <summary className="cursor-pointer text-slate-800 dark:text-slate-200">
            <Mono>{file.path}</Mono> <span className="ml-2"><StatusText status={file.status} /></span>
          </summary>
          <div className="mt-2 pl-4"><Diagnostics items={file.diagnostics} /></div>
        </details>
      ))}
    </div>
  );
}

/** Indented file list: folders appear once, before their content. */
function Tree({ files }: { files: Array<{ path: string; detail: ReactNode }> }) {
  const rows: ReactNode[] = [];
  let previous: string[] = [];
  for (const file of [...files].sort((a, b) => a.path.localeCompare(b.path))) {
    const parts = file.path.split('/');
    const folders = parts.slice(0, -1);
    let common = 0;
    while (common < folders.length && folders[common] === previous[common]) common += 1;
    for (let depth = common; depth < folders.length; depth += 1) {
      rows.push(
        <li key={`dir:${folders.slice(0, depth + 1).join('/')}`} style={{ paddingLeft: depth * 18 }} className="py-1 font-mono text-xs font-semibold text-slate-700 dark:text-slate-300">
          {folders[depth]}/
        </li>
      );
    }
    previous = folders;
    rows.push(
      <li key={file.path} style={{ paddingLeft: folders.length * 18 }} className="flex flex-wrap items-baseline justify-between gap-x-4 py-1">
        <Mono>{parts[parts.length - 1]}</Mono>
        <span className="text-xs text-slate-500 dark:text-slate-400">{file.detail}</span>
      </li>
    );
  }
  return <ul className={`${CARD} px-4 py-3 text-slate-800 dark:text-slate-200`}>{rows}</ul>;
}

function DependencyTable({ dependencies }: { dependencies: ExternalDependencyInfo[] }) {
  return (
    <DataTable
      head={['Dépendance', 'Membres utilisés', 'État', 'Remplacement', 'Piste non vérifiée']}
      empty="Aucune dépendance externe."
      rows={dependencies.map((d) => [
        <Mono>{d.specifier}{d.declared_version ? ` ${d.declared_version}` : ''}</Mono>,
        <Mono>{d.members_used.join(', ') || '—'}</Mono>,
        <span className={`text-xs font-medium ${TONE[DEPENDENCY[d.status].tone]}`}>{DEPENDENCY[d.status].label}</span>,
        <Mono>{Object.entries(d.replacements).map(([k, v]) => `${k} → ${v}`).join(', ') || '—'}</Mono>,
        d.status === 'replaced' ? '—' : d.candidate ?? '—',
      ])}
    />
  );
}

function AnalysisTab({ overview }: { overview: ProjectOverview }) {
  const { analysis, project } = overview;
  const { summary, operations, graph } = analysis;
  const rows = (items: Array<[string, number]>) => items.map(([label, value]) => [label, <span className="tabular-nums">{value}</span>]);
  return (
    <div className="space-y-6">
      <NoticeBanner tone="info" title={`${summary.translatable} module(s) sur ${summary.modules} sans blocage connu`}>
        {analysis.note}
      </NoticeBanner>
      <div className="grid gap-6 md:grid-cols-2">
        <Section title="Inventaire">
          <DataTable
            head={['Élément', 'Nombre']}
            empty=""
            rows={rows([
              ['Fichiers importés', summary.files_total],
              ...Object.entries(analysis.languages).map(([k, v]): [string, number] => [`Fichiers ${LANGUAGE[k] ?? k}`, v]),
              ['Imports internes', summary.imports_internal],
              ['Imports externes', summary.imports_external],
              ['Imports non résolus', summary.imports_unresolved],
              ['Cycles', summary.cycles],
            ])}
          />
        </Section>
        <Section title="Opérations à prévoir">
          <DataTable
            head={['Opération', 'Nombre']}
            empty=""
            rows={rows([
              ['Fichiers à corriger d’abord', operations.files_to_fix_first],
              ['Fichiers à traduire', operations.files_to_translate],
              ['Imports à réécrire', operations.imports_to_rewrite],
              ['Dépendances à examiner', operations.dependencies_to_review],
              ['Fichiers à copier', operations.files_to_copy],
              ['Lancements à adapter', operations.launch_scripts_to_adapt],
            ])}
          />
        </Section>
      </div>
      <Section title="Dépendances externes"><DependencyTable dependencies={analysis.dependencies} /></Section>
      {analysis.diagnostics.length > 0 && <Section title="Diagnostics du projet"><Diagnostics items={analysis.diagnostics} /></Section>}
      <Section title="Diagnostics par fichier"><FileDiagnostics files={analysis.files} /></Section>
      <Section title="Structures principales">
        <DataTable
          head={['Fichier', 'Déclarations']}
          empty="Aucune déclaration."
          rows={analysis.files.filter((f) => f.symbols.length > 0).map((f) => [
            <Mono>{f.path}</Mono>,
            <Mono>{f.symbols.map((s) => s.signature).join(' · ')}</Mono>,
          ])}
        />
      </Section>
      <Section title="Points d’entrée et modules inutilisés">
        <div className="space-y-1 text-sm text-slate-700 dark:text-slate-300">
          {graph.entry_points.map((e) => <p key={e.path}><Mono>{e.path}</Mono> : {e.reason}</p>)}
          {graph.entry_points.length === 0 && <p>Aucun point d’entrée identifié.</p>}
          {graph.unused_certainty === 'undetermined' ? (
            <p>Modules inutilisés : non établi. {graph.unused_reason}</p>
          ) : (
            <p>Modules inutilisés : {graph.unused.length ? <Mono>{graph.unused.join(', ')}</Mono> : 'aucun'}</p>
          )}
        </div>
      </Section>
      {project.skipped.length > 0 && (
        <Section title="Éléments ignorés à l’import">
          <DataTable head={['Chemin', 'Raison']} empty="" rows={project.skipped.map((s) => [<Mono>{s.path}</Mono>, s.reason])} />
        </Section>
      )}
    </div>
  );
}

function GraphTab({ overview }: { overview: ProjectOverview }) {
  const { graph } = overview.analysis;
  return (
    <div className="space-y-6">
      <DependencyGraph graph={graph} />
      {graph.cycles.length > 0 && (
        <NoticeBanner tone="unavailable" title={`${graph.cycles.length} cycle(s) d’imports`}>
          {graph.cycles.map((c) => c.join(' ↔ ')).join(' ; ')}
        </NoticeBanner>
      )}
      <Section title="Imports">
        <DataTable
          head={['Fichier', 'Ligne', 'Import', 'Résolution']}
          empty="Aucun import."
          rows={graph.edges.map((e) => [
            <Mono>{e.source}</Mono>,
            <span className="tabular-nums">{e.line}</span>,
            <Mono>{e.specifier}{e.symbols.length ? ` (${e.symbols.join(', ')})` : ''}</Mono>,
            e.kind === 'internal' ? (
              <Mono>{e.target}</Mono>
            ) : (
              <span className={`text-xs font-medium ${e.kind === 'unresolved' ? TONE.bad : TONE.muted}`}>
                {{ unresolved: 'Introuvable', stdlib: 'Bibliothèque standard', external: 'Paquet externe' }[e.kind]}
              </span>
            ),
          ])}
        />
      </Section>
    </div>
  );
}

const STAGE = { analysis: 'Analyse du projet', translation: 'Traduction', validation: 'Validation du projet cible' };

function TranslationTab({
  overview,
  progress,
  running,
  cancelling,
  onStart,
  onCancel,
}: {
  overview: ProjectOverview;
  progress: TranslationProgress | null;
  running: boolean;
  cancelling: boolean;
  onStart: (resume: boolean) => void;
  onCancel: () => void;
}) {
  const { translation } = overview;
  const interrupted = !running && progress?.state === 'running';
  const resumable = !running && (interrupted || progress?.state === 'cancelled' || progress?.state === 'error');
  const total = progress?.total ?? 0;
  const done = progress?.done ?? 0;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-3">
        {running ? (
          <button type="button" disabled={cancelling} onClick={onCancel} className={SECONDARY}>{cancelling ? 'Annulation après l’étape en cours…' : 'Annuler la traduction'}</button>
        ) : (
          <>
            {resumable && <button type="button" onClick={() => onStart(true)} className={PRIMARY}>Reprendre</button>}
            <button type="button" onClick={() => onStart(false)} className={resumable || translation ? SECONDARY : PRIMARY}>
              {translation || resumable ? 'Tout retraduire' : 'Traduire le projet'}
            </button>
          </>
        )}
      </div>
      {running && (
        <div role="status" className={`space-y-2 p-4 ${CARD}`}>
          <p className="text-sm text-slate-700 dark:text-slate-300">
            {STAGE[progress?.stage ?? 'analysis']}
            {progress?.stage === 'translation' && ` : ${done} fichier(s) sur ${total}`}
          </p>
          <div className="h-2 overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
            <div className="h-full bg-blue-600 transition-all" style={{ width: `${total ? Math.round((done / total) * 100) : 3}%` }} />
          </div>
          {progress?.current && <Mono>{progress.current}</Mono>}
        </div>
      )}
      {resumable && (
        <NoticeBanner
          tone={progress?.state === 'error' ? 'unavailable' : 'pending'}
          title={progress?.state === 'cancelled' ? 'Traduction annulée' : progress?.state === 'error' ? 'La traduction a échoué' : 'Traduction interrompue'}
        >
          {progress?.error ? `${progress.error} ` : ''}
          {done} fichier(s) sur {total} déjà traités. « Reprendre » repart de là.
        </NoticeBanner>
      )}
      {translation && !running && (
        <>
          <NoticeBanner
            tone={translation.status === 'completed' ? 'success' : 'unavailable'}
            title={
              translation.status === 'partial' && translation.validation.status === 'failed'
                ? 'Traduction partielle : le code généré ne compile pas'
                : translation.status === 'partial' && translation.validation.status !== 'passed'
                  ? 'Traduction partielle : compilation non vérifiée'
                  : { completed: 'Tous les modules sont traduits', partial: 'Traduction partielle', blocked: 'Aucun module traduit' }[translation.status]
            }
          >
            {translation.validation.message} {translation.validation.functional_note}
          </NoticeBanner>
          <Section title="Résultat">
            <DataTable
              head={['État', 'Fichiers']}
              empty=""
              rows={Object.entries(translation.counts).map(([status, count]) => [<StatusText status={status} />, <span className="tabular-nums">{count}</span>])}
            />
          </Section>
          {translation.diagnostics.length > 0 && <Section title="Diagnostics du projet"><Diagnostics items={translation.diagnostics} /></Section>}
          <Section title="Diagnostics par fichier"><FileDiagnostics files={translation.files} /></Section>
          <Section title="Lancement">
            <DataTable
              head={['Origine', 'Commande source', 'Commande cible']}
              empty="Aucune commande de lancement relevée."
              rows={translation.launch_scripts.map((s) => [
                <Mono>{s.origin}</Mono>,
                <Mono>{s.source_command}</Mono>,
                s.target_command ? <Mono>{s.target_command}</Mono> : <span className={`text-xs ${TONE.warn}`}>{s.note}</span>,
              ])}
            />
          </Section>
        </>
      )}
    </div>
  );
}

function DiffView({ diff }: { diff: FileDiff }) {
  const [mode, setMode] = useState<'diff' | 'side'>('side');
  const pane = 'max-h-[480px] overflow-auto whitespace-pre p-3 font-mono text-xs leading-5 text-slate-800 dark:text-slate-200';
  return (
    <div className={CARD}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 px-4 py-2">
        <Mono>{diff.path}{diff.target_path && diff.target_path !== diff.path ? ` → ${diff.target_path}` : ''}</Mono>
        <div className="flex gap-2 text-xs">
          {(['side', 'diff'] as const).map((m) => (
            <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)} className={mode === m ? 'font-semibold text-blue-700 dark:text-blue-300' : 'text-slate-500 dark:text-slate-400'}>
              {m === 'side' ? 'Côte à côte' : 'Différences'}
            </button>
          ))}
        </div>
      </div>
      {mode === 'side' ? (
        <div className="grid divide-slate-200 dark:divide-slate-800 md:grid-cols-2 md:divide-x">
          <pre tabIndex={0} aria-label="Fichier source" className={pane}>{diff.source || '(absent de la source)'}</pre>
          <pre tabIndex={0} aria-label="Fichier cible" className={pane}>{diff.target || diff.rejected_code || '(aucun fichier cible)'}</pre>
        </div>
      ) : (
        <pre tabIndex={0} className={pane}>
          {diff.diff
            ? diff.diff.split('\n').map((line, i) => (
                <div key={i} className={line.startsWith('+') ? 'bg-emerald-50 dark:bg-emerald-950/50' : line.startsWith('-') ? 'bg-red-50 dark:bg-red-950/50' : undefined}>
                  {line || ' '}
                </div>
              ))
            : 'Fichiers identiques.'}
        </pre>
      )}
      {diff.rejected_code && (
        <p className={`px-4 py-2 text-xs ${TONE.bad}`}>Ce code a été rejeté par la validation et ne sera pas exporté.</p>
      )}
    </div>
  );
}

function ComparisonTab({ id }: { id: string }) {
  const [data, setData] = useState<ComparisonResult | null>(null);
  const [diff, setDiff] = useState<FileDiff | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchComparison(id).then(setData).catch((err) => setError(message(err, 'Comparaison impossible.')));
  }, [id]);

  const open = (path: string) => {
    setError(null);
    fetchDiff(id, path).then(setDiff).catch((err) => setError(message(err, 'Lecture du fichier impossible.')));
  };

  if (!data) return error ? <ErrorState message={error} /> : <LoadingState label="Comparaison…" />;
  return (
    <div className="space-y-6">
      <p className="text-sm text-slate-700 dark:text-slate-300">
        {data.summary.modified} modifié(s), {data.summary.added} ajouté(s), {data.summary.removed} supprimé(s), {data.summary.unchanged} inchangé(s).
        Sélectionnez un fichier pour voir son contenu.
      </p>
      {error && <NoticeBanner tone="unavailable" title="Fichier non affiché">{error}</NoticeBanner>}
      <DataTable
        head={['Source', 'Cible', 'Changement', 'État']}
        empty=""
        rows={data.files.map((f) => [
          <button type="button" className="text-left text-blue-700 dark:text-blue-400 hover:underline" onClick={() => open(f.source ?? f.target ?? '')}>
            <Mono>{f.source ?? `(nouveau) ${f.target ?? ''}`}</Mono>
          </button>,
          <Mono>{f.target ?? '—'}</Mono>,
          <span className="text-xs">{CHANGE[f.change]}</span>,
          <StatusText status={f.status} />,
        ])}
      />
      {diff && <DiffView key={diff.path} diff={diff} />}
      <Section title="Fonctions">
        <DataTable
          head={['Fichier', 'Source', 'Cible']}
          empty="Aucune fonction."
          rows={data.functions.map((f) => [
            <Mono>{f.path}</Mono>,
            <Mono>{f.source_signature}</Mono>,
            f.target_signature ? <Mono>{f.target_signature}</Mono> : <span className={`text-xs font-medium ${TONE.bad}`}>Non traduite</span>,
          ])}
        />
      </Section>
      <Section title="Dépendances"><DependencyTable dependencies={data.dependencies} /></Section>
      <Section title="Éléments non traduits">
        <DataTable
          head={['Fichier', 'Élément', 'Raison']}
          empty="Aucun."
          rows={data.untranslated.map((u) => [<Mono>{u.path}</Mono>, <Mono>{u.element}</Mono>, STATUS[u.reason]?.label ?? u.reason])}
        />
      </Section>
    </div>
  );
}

function ValidationTab({ id }: { id: string }) {
  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [data, setData] = useState<ValidationResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [step, setStep] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([fetchSandbox(), fetchValidation(id), fetchValidationProgress(id)])
      .then(([status, result, progress]) => {
        setSandbox(status);
        setData(result);
        setRunning(progress.running);
      })
      .catch((err) => setError(message(err, 'État de la validation illisible.')));
  }, [id]);

  useEffect(() => {
    if (!running) return;
    let stopped = false;
    let timer = 0;
    const poll = async () => {
      try {
        const res = await fetchValidationProgress(id);
        if (stopped) return;
        setStep(res.progress?.current ?? null);
        if (!res.running) {
          if (res.error) setError(res.error);
          setData(await fetchValidation(id));
          setRunning(false);
          return;
        }
      } catch {
        // The server may be restarting: keep polling.
      }
      if (!stopped) timer = window.setTimeout(() => void poll(), 400);
    };
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [running, id]);

  if (!sandbox || !data) return error ? <ErrorState message={error} /> : <LoadingState label="Vérification de la sandbox…" />;
  const active = sandbox.backends.find((b) => b.available);
  return (
    <div className="space-y-6">
      <NoticeBanner
        tone={active ? 'info' : 'unavailable'}
        title={active ? `Sandbox ${active.name} disponible` : 'Exécution refusée : aucune sandbox sécurisée sur cette machine'}
      >
        {active ? 'Son auto-test d’isolation vient de réussir. Détail dans « État du moteur ».' : sandbox.backends[0]?.reason}
      </NoticeBanner>
      <ValidationLauncher
        available={sandbox.available}
        running={running}
        step={step}
        example='[{"path": "main.py", "function": "add", "args": [1, 2]}]'
        onStart={(cases) => {
          setError(null);
          setStep(null);
          validateProject(id, cases)
            .then(() => setRunning(true))
            .catch((err) => setError(message(err, 'Validation impossible.')));
        }}
        onCancel={() => void cancelProject(id).catch((err) => setError(message(err, 'Arrêt impossible.')))}
      />
      {error && <NoticeBanner tone="unavailable" title="Validation non effectuée">{error}</NoticeBanner>}
      {!running && data.progress?.state === 'cancelled' && (
        <NoticeBanner tone="pending" title="Validation arrêtée">
          {data.report ? 'Le rapport ci-dessous est celui de la validation précédente.' : 'Aucun résultat n’a été enregistré.'}
        </NoticeBanner>
      )}
      {!running && data.report && <ValidationReport report={data.report} markdown={data.markdown} />}
    </div>
  );
}

function ExportTab({ id, overview, onExported }: { id: string; overview: ProjectOverview; onExported: () => void }) {
  const [destination, setDestination] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<string | null>(null);
  const last = overview.last_export;

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await exportProject(id, destination.trim());
      onExported();
    } catch (err) {
      setError(message(err, 'Export impossible.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <NoticeBanner tone="unavailable" title="Un projet exporté n’est pas un projet prouvé équivalent">
        La traduction vérifie la syntaxe, les imports et, vers TypeScript, JavaScript (types JSDoc) ou Java (javac), les types. L’onglet Validation compare en plus les comportements sur des cas exécutés ; son rapport est joint à l’export.
      </NoticeBanner>
      <div className={`space-y-4 p-5 ${CARD}`}>
        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
          Nouveau répertoire de destination (optionnel, il ne doit pas exister)
          <input
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
            placeholder="Par défaut : espace de travail de CodeTranslator"
            className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 font-mono text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
          />
        </label>
        <div className="flex flex-wrap gap-3">
          <button type="button" disabled={busy} onClick={() => void run()} className={PRIMARY}>{busy ? 'Export…' : 'Exporter le projet'}</button>
          <button
            type="button"
            className={SECONDARY}
            onClick={() => fetchReport(id).then((r) => setReport(r.markdown)).catch((err) => setError(message(err, 'Rapport indisponible.')))}
          >
            Voir le rapport
          </button>
        </div>
        {error && <NoticeBanner tone="unavailable" title="Opération refusée">{error}</NoticeBanner>}
      </div>
      {last && (
        <div className={`space-y-3 p-5 text-sm text-slate-700 dark:text-slate-300 ${CARD}`}>
          <p className="font-semibold text-slate-900 dark:text-slate-100">Dernier export : {last.files} fichiers</p>
          <Mono>{last.path}</Mono>
          <p>{last.source_integrity.note}</p>
          <a href={exportZipUrl(id)} download className={`inline-flex items-center gap-2 ${SECONDARY}`}>
            <Download className="h-4 w-4" aria-hidden="true" /> Télécharger le ZIP
          </a>
        </div>
      )}
      {report && <pre className={`max-h-[560px] overflow-auto whitespace-pre-wrap p-4 font-mono text-xs leading-5 text-slate-800 dark:text-slate-200 ${CARD}`}>{report}</pre>}
    </div>
  );
}

export function ProjectWorkspace({ id, onClose, onSettings }: { id: string; onClose: () => void; onSettings: () => void }) {
  const [tab, setTab] = useState<Tab>('analysis');
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [progress, setProgress] = useState<TranslationProgress | null>(null);
  const [running, setRunning] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await fetchOverview(id);
      for (const file of data.translation?.files ?? []) {
        if (file.status === 'translated' && file.supplement?.origin === 'ai') file.status = 'ai_translated';
      }
      setOverview(data);
      setProgress(data.progress);
      setRunning(data.running);
    } catch (err) {
      setError(message(err, 'Projet illisible.'));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!running) return;
    let stopped = false;
    let timer = 0;
    const poll = async () => {
      try {
        const res = await fetchProgress(id);
        if (stopped) return;
        setProgress(res.progress);
        if (!res.running) {
          await load();
          return;
        }
      } catch {
        // The server may be restarting: keep polling.
      }
      if (!stopped) timer = window.setTimeout(() => void poll(), 500);
    };
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [running, id, load]);

  const act = async (action: () => Promise<unknown>) => {
    setActionError(null);
    try {
      await action();
    } catch (err) {
      setActionError(message(err, 'Opération impossible.'));
    }
  };

  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!overview) return <LoadingState label="Ouverture du projet…" />;

  const { project, analysis, translation } = overview;
  const other: TargetLanguage = project.target_language === 'python' ? 'typescript' : 'python';
  const exportable = translation !== null && translation.status !== 'blocked' && !running;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <button type="button" onClick={onClose} className="inline-flex items-center gap-1.5 text-sm text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100">
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Tous les projets
      </button>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">{project.name}</h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            {LANGUAGE[project.source_language]} vers {LANGUAGE[project.target_language]}, depuis <Mono>{project.origin.location}</Mono>
            {project.origin.commit && <> (commit <Mono>{project.origin.commit.slice(0, 8)}</Mono>)</>}
          </p>
        </div>
        {(analysis.languages[project.target_language] ?? 0) > 0 && (
          <button type="button" disabled={running} className={SECONDARY} onClick={() => void act(async () => { await analyzeProject(id, other); await load(); })}>
            Traduire plutôt vers {LANGUAGE[other]}
          </button>
        )}
      </div>

      <nav aria-label="Sections du projet" className="flex flex-wrap border-b border-slate-200 dark:border-slate-800">
        {TABS.map((item) => {
          const disabled = ((item.id === 'comparison' || item.id === 'validation' || item.id === 'assistance') && (!translation || running)) || (item.id === 'export' && !exportable);
          return (
            <button
              key={item.id}
              type="button"
              disabled={disabled}
              title={disabled ? 'Disponible après une traduction' : undefined}
              aria-current={tab === item.id ? 'page' : undefined}
              onClick={() => setTab(item.id)}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium disabled:opacity-40 ${
                tab === item.id ? 'border-blue-600 text-blue-700 dark:text-blue-300' : 'border-transparent text-slate-600 dark:text-slate-400'
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </nav>

      {actionError && <NoticeBanner tone="unavailable" title="Opération refusée">{actionError}</NoticeBanner>}
      {tab === 'analysis' && <AnalysisTab overview={overview} />}
      {tab === 'tree' && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Section title="Source">
            <Tree files={analysis.files.map((f) => ({ path: f.path, detail: <StatusText status={f.status} /> }))} />
          </Section>
          <Section title="Cible">
            {translation ? (
              <Tree
                files={[
                  ...translation.files.filter((f) => f.target_path).map((f) => ({ path: f.target_path as string, detail: <StatusText status={f.status} /> })),
                  ...translation.generated.map((path) => ({ path, detail: <StatusText status="generated" /> })),
                ]}
              />
            ) : (
              <p className="text-sm text-slate-500 dark:text-slate-400">Disponible après la traduction.</p>
            )}
          </Section>
        </div>
      )}
      {tab === 'graph' && <GraphTab overview={overview} />}
      {tab === 'translation' && (
        <TranslationTab
          overview={overview}
          progress={progress}
          running={running}
          cancelling={cancelling}
          onStart={(resume) =>
            void act(async () => {
              await translateProject(id, resume);
              setProgress(null);
              setCancelling(false);
              setRunning(true);
            })
          }
          onCancel={() => void act(async () => { await cancelProject(id); setCancelling(true); })}
        />
      )}
      {tab === 'assistance' && translation && !running && <AssistancePanel id={id} onChanged={load} onSettings={onSettings} />}
      {tab === 'comparison' && translation && !running && <ComparisonTab key={translation.finished_at} id={id} />}
      {tab === 'validation' && translation && !running && <ValidationTab key={translation.finished_at} id={id} />}
      {tab === 'export' && exportable && <ExportTab id={id} overview={overview} onExported={() => void load()} />}
    </div>
  );
}
