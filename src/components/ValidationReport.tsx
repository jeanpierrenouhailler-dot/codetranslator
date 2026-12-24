import { useState } from 'react';
import { NoticeBanner } from './StatusView';
import { CARD, DataTable, Mono, Section, TONE } from './ui';
import type { CallObservation, CheckStatus, ConformanceReport, EncodedValue, Judgement, SandboxStatus } from '../types/validation';

const SIDES = [
  ['source', 'Source'],
  ['target', 'Cible'],
] as const;
export const CHECK: Record<CheckStatus, { label: string; tone: keyof typeof TONE }> = {
  passed: { label: 'Réussi', tone: 'ok' },
  failed: { label: 'Échec', tone: 'bad' },
  not_run: { label: 'Non exécuté', tone: 'muted' },
};
const OUTCOME: Record<Judgement['outcome'], { label: string; tone: keyof typeof TONE }> = {
  identical: { label: 'Identique', tone: 'ok' },
  normalized: { label: 'Identique après normalisation', tone: 'ok' },
  different: { label: 'Différent', tone: 'bad' },
  not_comparable: { label: 'Non comparable', tone: 'warn' },
};
const VERDICT: Record<ConformanceReport['verdict'], { label: string; tone: 'info' | 'unavailable' }> = {
  refused: { label: 'Exécution refusée : rien n’a été testé', tone: 'unavailable' },
  failed: { label: 'Échec côté cible', tone: 'unavailable' },
  differences: { label: 'Différences observées', tone: 'unavailable' },
  inconclusive: { label: 'Non concluant', tone: 'unavailable' },
  no_difference: { label: 'Aucune différence observée sur les cas exécutés', tone: 'info' },
};
const DIFFERENCE: Record<string, string> = {
  value: 'valeur retournée',
  exception: 'une seule version lève une exception',
  exception_message: 'message d’exception',
  exception_type: 'type d’exception',
  stdout: 'sortie standard',
  arguments: 'arguments modifiés',
  exit_code: 'code de sortie',
  files: 'fichiers écrits',
  status: 'arrêt par une limite',
  limit: 'arrêt par une limite',
};
const CHECK_NAME: Record<string, string> = {
  host_files_hidden: 'Fichiers de la machine invisibles',
  root_read_only: 'Racine en lecture seule',
  network_blocked: 'Réseau bloqué',
  unprivileged_user: 'Utilisateur sans privilège',
  no_new_privileges: 'Élévation de privilèges interdite',
  seccomp_active: 'Appels système filtrés',
  host_processes_hidden: 'Processus de la machine invisibles',
  environment_clean: 'Variables d’environnement nettoyées',
  kernel_limits_applied: 'Limites relues dans le noyau',
};
const RUN_STATUS: Record<string, string> = {
  completed: 'Terminé',
  timeout: 'Durée dépassée',
  cpu_exceeded: 'Temps CPU dépassé',
  memory_exceeded: 'Mémoire dépassée',
  output_exceeded: 'Sortie trop volumineuse',
  policy_denied: 'Refusé',
  error: 'Erreur de sandbox',
};

const Tone = ({ tone, children }: { tone: keyof typeof TONE; children: string }) => (
  <span className={`text-xs font-medium ${TONE[tone]}`}>{children}</span>
);

function decode(value: EncodedValue | undefined): string {
  if (!value) return '—';
  if (value.t === 'null') return value.undefined ? 'undefined' : 'null';
  if (value.t === 'array') return `[${(value.v as EncodedValue[]).map(decode).join(', ')}]`;
  if (value.t === 'object') {
    return `{${Object.entries(value.v as Record<string, EncodedValue>).map(([k, v]) => `${k}: ${decode(v)}`).join(', ')}}`;
  }
  if (value.t === 'int' || value.t === 'float') {
    const text = String(value.v);
    const number = text.includes('0x') ? (text.startsWith('-') ? -BigInt(text.slice(1)) : BigInt(text)).toString() : text;
    return value.integral ? `${number}.0` : number;
  }
  return value.t === 'opaque' ? `(${String(value.v)})` : JSON.stringify(value.v);
}

export function observation(call: CallObservation): string {
  if (call.error) return `${call.error.name} : ${call.error.message}`;
  if (call.state !== 'done') return call.state === 'stopped' ? 'Arrêté par une limite' : 'Non exécuté';
  return decode(call.value) + (call.stdout ? ` ; affiche ${JSON.stringify(call.stdout)}` : '');
}

const explanation = (item: Judgement): string =>
  item.differences.map((d) => DIFFERENCE[d] ?? d).join(', ') || item.rules.join(', ') || item.reason || '—';

/** What this machine can really isolate, refusals included. */
export function SandboxPanel({ status }: { status: SandboxStatus }) {
  const active = status.backends.find((b) => b.available);
  return (
    <div className="space-y-4">
      <NoticeBanner
        tone={active ? 'info' : 'unavailable'}
        title={active ? `Exécution isolée disponible avec ${active.name}` : 'Exécution refusée : aucune sandbox sécurisée sur cette machine'}
      >
        {active?.reason ?? status.backends[0]?.reason}
      </NoticeBanner>
      <DataTable
        head={['Technologie', 'État', 'Explication']}
        empty=""
        rows={status.backends.map((b) => [
          <Mono>{b.name}</Mono>,
          <Tone tone={b.available ? 'ok' : 'muted'}>{b.available ? 'Utilisée' : 'Non utilisée'}</Tone>,
          b.reason,
        ])}
      />
      {active && (
        <ul className="grid gap-x-6 gap-y-1 text-sm text-slate-700 dark:text-slate-300 sm:grid-cols-2">
          {active.checks.map((c) => (
            <li key={c.name}><Tone tone={c.passed ? 'ok' : 'bad'}>{c.passed ? 'Vérifié' : 'Échec'}</Tone> {CHECK_NAME[c.name] ?? c.name}</li>
          ))}
        </ul>
      )}
      <DataTable
        head={['Politique', 'Mémoire', 'Processus', 'Temps CPU', 'Durée', 'Réseau']}
        empty=""
        rows={status.policies.map((p) => [
          <Mono>{p.name}</Mono>,
          `${p.max_memory_mb} Mo`,
          p.max_processes,
          `${p.max_cpu_seconds} s`,
          `${p.timeout_seconds} s`,
          p.allow_network ? 'Autorisé' : 'Interdit',
        ])}
      />
      <DataTable
        head={['Plateforme', 'Exécution', 'Note']}
        empty=""
        rows={status.platforms.map((p) => [p.name, <Tone tone={p.supported ? 'ok' : 'bad'}>{p.supported ? 'Possible' : 'Refusée'}</Tone>, p.note])}
      />
    </div>
  );
}

function Checks({ report }: { report: ConformanceReport }) {
  const rows = SIDES.flatMap(([side, name]) => {
    const tests = report.tests[side];
    const counts = tests.status === 'not_run' ? tests.message : `${tests.passed ?? 0} réussi(s), ${tests.failed ?? 0} échoué(s)`;
    return [
      { name, kind: 'Syntaxe', status: report.syntax[side].status, text: report.syntax[side].message },
      { name, kind: 'Compilation', status: report.compilation[side].status, text: report.compilation[side].message },
      { name, kind: 'Tests', status: tests.status, text: counts },
    ];
  });
  const errors = SIDES.flatMap(([side, name]) => [
    ...[...(report.syntax[side].errors ?? []), ...(report.compilation[side].errors ?? [])].map((e) => [name, <Mono>{e.path}</Mono>, e.message]),
    ...(report.tests[side].cases ?? []).filter((c) => c.state === 'failed').map((c) => [name, <Mono>{c.name}</Mono>, c.message]),
  ]);
  return (
    <div className="space-y-3">
      <DataTable
        head={['Version', 'Contrôle', 'État', 'Détail']}
        empty=""
        rows={rows.map((r) => [r.name, r.kind, <Tone tone={CHECK[r.status].tone}>{CHECK[r.status].label}</Tone>, r.text])}
      />
      {errors.length > 0 && <DataTable head={['Version', 'Élément', 'Erreur']} empty="" rows={errors} />}
    </div>
  );
}

function Behaviour({ report }: { report: ConformanceReport }) {
  const [all, setAll] = useState(false);
  const { functions, programs, summary } = report.behaviour;
  const shown = functions.filter((f) => all || f.outcome === 'different' || f.outcome === 'not_comparable');
  const rules = [...new Set([...functions, ...programs].flatMap((i) => i.rules))];
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-700 dark:text-slate-300">
        {summary.identical} identique(s), {summary.normalized} identique(s) après normalisation, {summary.different} différent(s),{' '}
        {summary.not_comparable} non comparable(s).
      </p>
      {programs.map((p) => (
        <details key={p.path} open={p.outcome !== 'identical'} className={`px-4 py-3 ${CARD}`}>
          <summary className="cursor-pointer text-sm text-slate-800 dark:text-slate-200">
            Programme <Mono>{p.path}</Mono> <Tone tone={OUTCOME[p.outcome].tone}>{OUTCOME[p.outcome].label}</Tone>
            {p.outcome !== 'identical' && <span className="text-xs text-slate-500 dark:text-slate-400"> : {explanation(p)}</span>}
          </summary>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            {SIDES.map(([side, name]) => (
              <div key={side} className="min-w-0">
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  {name} : code {p[side].exit_code ?? '—'}, {p[side].duration_ms} ms, {Object.keys(p[side].file_changes).length} fichier(s) modifié(s)
                </p>
                <pre tabIndex={0} aria-label={`Sortie ${name}`} className="mt-1 max-h-60 overflow-auto rounded bg-slate-50 p-2 font-mono text-xs dark:bg-slate-950">
                  {p[side].stdout || '(aucune sortie)'}
                </pre>
              </div>
            ))}
          </div>
        </details>
      ))}
      {functions.length > 0 && (
        <>
          <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
            Afficher aussi les {functions.length} appels de fonctions, y compris identiques
          </label>
          <DataTable
            head={['Fonction', 'Arguments', 'Source', 'Cible', 'Résultat']}
            empty="Aucun appel différent."
            rows={shown.map((f) => [
              <Mono>{f.path} : {f.function}</Mono>,
              <Mono>{f.args.map((a) => JSON.stringify(a)).join(', ') || 'aucun'}</Mono>,
              <Mono>{observation(f.source)}</Mono>,
              <Mono>{observation(f.target)}</Mono>,
              <div>
                <Tone tone={OUTCOME[f.outcome].tone}>{OUTCOME[f.outcome].label}</Tone>
                {f.outcome !== 'identical' && <div className="text-xs text-slate-500 dark:text-slate-400">{explanation(f)}</div>}
              </div>,
            ])}
          />
        </>
      )}
      {rules.length > 0 && (
        <ul className="space-y-1 text-xs text-slate-600 dark:text-slate-400">
          {rules.map((r) => <li key={r}><span className="font-mono">{r}</span> : {report.normalization_rules[r]}</li>)}
        </ul>
      )}
    </div>
  );
}

export function ValidationReport({ report, markdown }: { report: ConformanceReport; markdown: string | null }) {
  const { backend, runtimes, policies } = report.environment;
  const verdict = VERDICT[report.verdict];
  return (
    <div className="space-y-6">
      <NoticeBanner tone={verdict.tone} title={verdict.label}>
        {report.message} {report.verdict === 'refused' ? '' : report.disclaimer} Rapport du{' '}
        {new Date(report.created_at).toLocaleString('fr-FR')}.
      </NoticeBanner>
      <Section title="Diagnostics de sécurité">
        <DataTable head={['Étape', 'Diagnostic']} empty="Aucune limite atteinte, aucun refus." rows={report.security.map((s) => [s.label, s.message])} />
      </Section>
      <Section title="Syntaxe, compilation et tests"><Checks report={report} /></Section>
      {report.verdict !== 'refused' && <Section title="Comportement"><Behaviour report={report} /></Section>}
      <Section title="Éléments non vérifiés">
        <DataTable
          head={['Fichier', 'Élément', 'Raison']}
          empty="Aucun."
          rows={report.unverified.map((u) => [<Mono>{u.path}</Mono>, <Mono>{u.element}</Mono>, u.reason])}
        />
      </Section>
      <Section title="Environnement et politique appliquée">
        <p className="text-sm text-slate-700 dark:text-slate-300">
          {backend.available ? `Sandbox ${backend.name}` : 'Aucune sandbox'} : {backend.reason} {Object.values(runtimes).map((v) => v.split(' (')[0]).join(', ')}
        </p>
        <DataTable
          head={['Politique', 'Mémoire', 'Processus', 'Temps CPU', 'Durée', 'Réseau']}
          empty="Aucune exécution, aucune politique appliquée."
          rows={Object.entries(policies).map(([name, p]) => [
            <Mono>{name}</Mono>,
            `${p.applied.memory_max_bytes / 2 ** 20} Mo`,
            p.applied.pids_max,
            `${p.applied.cpu_seconds} s`,
            `${p.applied.wall_seconds} s`,
            'Interdit',
          ])}
        />
        <ul className="list-disc space-y-1 pl-5 text-xs text-slate-600 dark:text-slate-400">
          {report.restrictions.map((r) => <li key={r}>{r}</li>)}
        </ul>
      </Section>
      {report.logs.length > 0 && (
        <Section title={`Journaux (${report.logs.length} exécutions)`}>
          <div className={`divide-y divide-slate-100 dark:divide-slate-800 ${CARD}`}>
            {report.logs.map((log, i) => (
              <details key={i} className="px-4 py-2">
                <summary className="cursor-pointer text-sm text-slate-800 dark:text-slate-200">
                  {log.label}{' '}
                  <Tone tone={log.status === 'completed' ? 'muted' : 'bad'}>{RUN_STATUS[log.status] ?? log.status}</Tone>
                </summary>
                <div className="space-y-2 py-2 text-xs text-slate-600 dark:text-slate-400">
                  <p><Mono>{log.command}</Mono></p>
                  <p>
                    Code {log.exit_code ?? '—'}, {log.duration_ms} ms, CPU {log.cpu_ms} ms, mémoire maximale{' '}
                    {log.memory_peak_bytes ? `${Math.round(log.memory_peak_bytes / 2 ** 20)} Mo` : 'inconnue'}. {log.message}
                    {log.truncated ? ' Sortie tronquée.' : ''}
                  </p>
                  {(['stdout', 'stderr'] as const).map(
                    (s) => log[s] && (
                      <pre key={s} tabIndex={0} aria-label={s} className="max-h-60 overflow-auto rounded bg-slate-50 p-2 font-mono dark:bg-slate-950">{log[s]}</pre>
                    )
                  )}
                </div>
              </details>
            ))}
          </div>
        </Section>
      )}
      {markdown && (
        <a
          href={`data:text/markdown;charset=utf-8,${encodeURIComponent(markdown)}`}
          download="rapport-conformite.md"
          className="inline-block text-sm font-medium text-blue-700 hover:underline dark:text-blue-400"
        >
          Télécharger le rapport
        </a>
      )}
    </div>
  );
}
