import { useCallback, useEffect, useState } from 'react';
import { Views } from './CodeDiff';
import { LoadingState, NoticeBanner } from './StatusView';
import { CARD, DataTable, Mono, PRIMARY, SECONDARY, Section, TONE } from './ui';
import { CHECK, observation } from './ValidationReport';
import { callAi, cancelProject, fetchAiProgress, fetchAiStatus } from '../lib/api';
import type { AiKind, AiLevel, AiObservation, AiOverview, AiRecord, AiState, AiStatus } from '../types/ai';

const KIND: Record<AiKind, string> = { translate: 'Proposition de traduction', fix: 'Proposition de correction', explain: 'Explication' };
const LEVEL: Record<AiLevel, { label: string; tone: keyof typeof TONE }> = {
  unverified: { label: 'Non vérifiée', tone: 'bad' },
  syntax_valid: { label: 'Syntaxe valide seulement', tone: 'bad' },
  compiles: { label: 'Compile dans le projet', tone: 'warn' },
  tests_passed: { label: 'Tests du projet réussis', tone: 'warn' },
  behaviour_matched: { label: 'Même comportement sur les cas exécutés', tone: 'ok' },
};
const STATE: Record<AiState, string> = {
  prepared: 'Préparée, pas envoyée',
  proposed: 'À décider',
  explained: 'Explication reçue',
  rejected: 'Rejetée par les contrôles',
  failed: 'Échec',
  cancelled: 'Annulée',
  accepted: 'Acceptée',
  refused: 'Refusée',
  replaced: 'Remplacée par une autre',
  rolled_back: 'Retirée',
};
const CHECKS: Array<[string, string]> = [
  ['format', 'Format de la réponse'],
  ['references', 'Noms et éléments demandés'],
  ['security', 'Dépendances et appels interdits'],
  ['syntax', 'Syntaxe'],
  ['compilation', 'Compilation dans le projet'],
  ['tests', 'Tests du projet, en sandbox'],
  ['behaviour', 'Comparaison avec la source, en sandbox'],
];
const EVENT: Record<string, string> = {
  request_proposed: 'Envoi, proposition reçue',
  request_explained: 'Envoi, explication reçue',
  request_rejected: 'Envoi, réponse rejetée',
  request_failed: 'Envoi, échec',
  request_cancelled: 'Envoi annulé',
  accepted: 'Acceptation',
  refused: 'Refus',
  replaced: 'Remplacement',
  rolled_back: 'Retrait',
};

const message = (err: unknown) => (err instanceof Error ? err.message : 'Opération impossible.');
const date = (iso: string) => new Date(iso).toLocaleString('fr-FR');
function seen(side: AiObservation): string {
  if (!('exit_code' in side)) return observation(side);
  const error = side.stderr?.split('\n').find((line) => /^\s*\w*(Error|Exception)\b/.test(line));
  return `code de sortie ${side.exit_code} ; affiche ${JSON.stringify(side.stdout ?? '')}${error ? ` ; ${error.trim()}` : ''}`;
}

const Level = ({ level }: { level: AiLevel }) => <span className={`text-xs font-medium ${TONE[LEVEL[level].tone]}`}>{LEVEL[level].label}</span>;

function Items({ title, items }: { title: string; items: string[] | undefined }) {
  if (!items?.length) return null;
  return (
    <Section title={title}>
      <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700 dark:text-slate-300">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </Section>
  );
}

/** What would leave this application, word for word, before anything is sent. */
function Preview({ record, onSend, onClose }: { record: AiRecord; onSend: () => void; onClose: () => void }) {
  const [confirmed, setConfirmed] = useState(false);
  const { remote, host, model } = record.destination;
  return (
    <div className="space-y-4">
      <NoticeBanner
        tone={remote ? 'unavailable' : 'info'}
        title={remote ? `Ces données vont quitter votre ordinateur, vers ${host}` : 'Ces données restent sur cet ordinateur'}
      >
        Modèle {model}. Élément(s) : {record.elements.map((e) => e.name).join(', ')}. Commentaires retirés.{' '}
        {record.removed_secrets > 0 ? `${record.removed_secrets} secret(s) masqué(s).` : 'Aucun secret détecté.'}
      </NoticeBanner>
      {record.warnings.length > 0 && (
        <NoticeBanner tone="unavailable" title="Ce code contient du texte qui ressemble à des instructions pour une IA">
          {record.warnings.join(' ')}
        </NoticeBanner>
      )}
      <Section title="Contenu exact de l’envoi">
        <pre tabIndex={0} aria-label="Données transmises" className={`max-h-96 overflow-auto whitespace-pre-wrap p-4 font-mono text-xs leading-5 text-slate-800 dark:text-slate-200 ${CARD}`}>
          {record.prompt}
        </pre>
        <details className="text-sm text-slate-700 dark:text-slate-300">
          <summary className="cursor-pointer">Consignes fixes jointes à chaque envoi</summary>
          <pre className={`mt-2 whitespace-pre-wrap p-4 font-mono text-xs leading-5 ${CARD}`}>{record.system}</pre>
        </details>
      </Section>
      {remote && (
        <label className="flex items-start gap-2 text-sm text-slate-700 dark:text-slate-300">
          <input type="checkbox" className="mt-1" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>J’autorise l’envoi de ce contenu à {host}, pour cette demande seulement.</span>
        </label>
      )}
      {record.kind !== 'explain' && (
        <p className="text-sm text-slate-600 dark:text-slate-400">La réponse sera compilée, puis exécutée avec votre code dans la sandbox, sans réseau. Rien ne change dans la traduction sans votre accord.</p>
      )}
      <div className="flex flex-wrap gap-3">
        <button type="button" className={PRIMARY} disabled={remote && !confirmed} onClick={onSend}>
          {remote ? `Envoyer à ${host}` : 'Demander au modèle local'}
        </button>
        <button type="button" className={SECONDARY} onClick={onClose}>Ne pas envoyer</button>
      </div>
    </div>
  );
}

function Proposal({ record, onDecide }: { record: AiRecord; onDecide: (action: 'accept' | 'refuse' | 'retry', differences?: boolean) => void }) {
  const [accepted, setAccepted] = useState(false);
  const checks = record.checks ?? {};
  const changed = ['tests', 'behaviour'].some((name) => checks[name]?.status === 'failed');
  const after = record.after ?? record.code ?? record.proposal?.code;
  return (
    <div className="space-y-5">
      {record.error && <NoticeBanner tone="unavailable" title={STATE[record.state]}>{record.error}</NoticeBanner>}
      {record.explanation && (
        <>
          <NoticeBanner tone="unavailable" title="Explication écrite par une IA, non vérifiée">Elle peut contenir des erreurs. Elle ne change rien à la traduction.</NoticeBanner>
          <p className="text-sm text-slate-700 dark:text-slate-300">{record.explanation.summary}</p>
          <Items title="Détails" items={record.explanation.details} />
          <Items title="Incertitudes annoncées par le modèle" items={record.explanation.uncertainties} />
        </>
      )}
      {record.checks && !record.explanation && (
        <Section title="Contrôles effectués par CodeTranslator">
          <p className="text-sm text-slate-700 dark:text-slate-300">Niveau atteint : <Level level={record.level} /></p>
          <DataTable
            head={['Contrôle', 'Résultat', 'Détail']}
            empty=""
            rows={CHECKS.map(([name, label]) => [
              label,
              <span className={`text-xs font-medium ${TONE[CHECK[checks[name].status].tone]}`}>{CHECK[checks[name].status].label}</span>,
              checks[name].messages.join(' ') || '—',
            ])}
          />
        </Section>
      )}
      {after && (
        <Section title="Comparaison">
          <Views
            views={[
              { label: 'Avant et après', left: record.before ?? '(aucun fichier : le module était bloqué)', right: after, labels: ['Fichier actuel', record.after ? 'Fichier avec la proposition' : 'Code proposé'] },
              { label: 'Source et proposition', left: record.source_code, right: record.code ?? record.proposal?.code ?? after, labels: ['Éléments source', 'Code proposé par l’IA'] },
            ]}
          />
        </Section>
      )}
      {(record.differences?.length ?? 0) > 0 && (
        <Section title="Différences de comportement observées">
          <DataTable
            head={['Appel', 'Source', 'Proposition']}
            empty=""
            rows={(record.differences ?? []).map((d) => [
              <Mono>{d.args ? `${d.function}(${d.args.map((a) => JSON.stringify(a)).join(', ')})` : d.function}</Mono>,
              <Mono>{seen(d.source)}</Mono>,
              <Mono>{seen(d.target)}</Mono>,
            ])}
          />
        </Section>
      )}
      <Items title="Éléments incertains" items={[...(record.uncertain ?? []), ...(record.unverified ?? []).map((u) => `${u.element} : ${u.reason}`)]} />
      <Items title="Hypothèses du modèle" items={record.proposal?.assumptions} />
      <Items title="Modifications décrites par le modèle" items={record.proposal && [...record.proposal.changes, record.proposal.justification]} />
      <Items title="Retouches automatiques" items={record.adjustments} />
      {record.state === 'proposed' && (
        <div className="space-y-3">
          {changed && (
            <label className="flex items-start gap-2 text-sm text-slate-700 dark:text-slate-300">
              <input type="checkbox" className="mt-1" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
              <span>J’accepte ce code même si les contrôles montrent un comportement différent.</span>
            </label>
          )}
          <div className="flex flex-wrap gap-3">
            <button type="button" className={PRIMARY} disabled={changed && !accepted} onClick={() => onDecide('accept', changed)}>Accepter cette proposition</button>
            <button type="button" className={SECONDARY} onClick={() => onDecide('refuse')}>Refuser</button>
            <button type="button" className={SECONDARY} onClick={() => onDecide('retry')}>Demander une correction</button>
          </div>
        </div>
      )}
      {record.state === 'rejected' && <button type="button" className={SECONDARY} onClick={() => onDecide('retry')}>Demander une correction</button>}
    </div>
  );
}

export function AssistancePanel({ id, onChanged, onSettings }: { id: string; onChanged: () => Promise<void>; onSettings: () => void }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [data, setData] = useState<AiOverview | null>(null);
  const [record, setRecord] = useState<AiRecord | null>(null);
  const [running, setRunning] = useState(false);
  const [step, setStep] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const overview = await callAi<AiOverview>(id, 'overview');
    setData(overview);
    return overview;
  }, [id]);

  useEffect(() => {
    load().then((o) => setRunning(o.running)).catch((err) => setError(message(err)));
    fetchAiStatus().then(setStatus).catch((err) => setError(message(err)));
  }, [load]);

  const act = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!running) return;
    let stopped = false;
    let timer = 0;
    const poll = async () => {
      try {
        const res = await fetchAiProgress(id);
        if (stopped) return;
        setStep(res.progress?.current ?? null);
        if (!res.running) {
          if (res.error) setError(res.error);
          if (res.progress?.request_id) setRecord(await callAi<AiRecord>(id, 'record', { request_id: res.progress.request_id }));
          await load();
          setRunning(false);
          return;
        }
      } catch {
        // The server may be restarting: keep polling.
      }
      if (!stopped) timer = window.setTimeout(() => void poll(), 800);
    };
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [running, id, load]);

  if (!status || !data) return error ? <NoticeBanner tone="unavailable" title="Assistance indisponible">{error}</NoticeBanner> : <LoadingState label="Vérification de l’assistance…" />;

  const prepare = (kind: AiKind, path: string, basedOn?: string) =>
    void act(async () => setRecord(await callAi<AiRecord>(id, 'prepare', { kind, path, based_on: basedOn })));
  const show = (requestId: string) => void act(async () => setRecord(await callAi<AiRecord>(id, 'record', { request_id: requestId })));
  const send = (item: AiRecord) =>
    void act(async () => {
      await callAi(id, 'run', { request_id: item.id, confirm_remote: item.destination.remote ? item.digest : undefined });
      setStep(null);
      setRunning(true);
    });
  const decide = (item: AiRecord, action: 'accept' | 'refuse' | 'retry', differences?: boolean) => {
    if (action === 'retry') return prepare('fix', item.path, item.id);
    void act(async () => {
      await callAi(id, action, { request_id: item.id, accept_differences: differences || undefined });
      setRecord(null);
      await load();
      if (action === 'accept') await onChanged();
    });
  };

  return (
    <div className="space-y-6">
      <NoticeBanner tone={status.ready ? 'info' : 'unavailable'} title={
        !status.enabled ? 'Assistance IA désactivée'
          : !status.ready ? 'Assistance IA non prête'
            : status.destination?.remote ? `Modèle distant, sur ${status.destination.host}` : 'Modèle local prêt'
      }>
        {status.reason} Le moteur traduit sans IA ; elle ne traite que les éléments qu’il bloque.{' '}
        <button type="button" className="font-medium underline" onClick={onSettings}>Ouvrir les paramètres</button>
      </NoticeBanner>
      {error && <NoticeBanner tone="unavailable" title="Opération refusée">{error}</NoticeBanner>}

      {running && (
        <div role="status" className="flex flex-wrap items-center gap-4 text-sm text-slate-700 dark:text-slate-300">
          <button type="button" className={SECONDARY} onClick={() => void cancelProject(id).catch((err) => setError(message(err)))}>Annuler la demande</button>
          <span>{step ?? 'Démarrage…'}. Un modèle local peut prendre plusieurs minutes.</span>
        </div>
      )}
      {!running && record && (
        <div className={`space-y-5 p-5 ${CARD}`}>
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">{KIND[record.kind]} pour <Mono>{record.path}</Mono></h2>
            <button type="button" className="text-sm text-blue-700 dark:text-blue-400 hover:underline" onClick={() => setRecord(null)}>Fermer</button>
          </div>
          {record.state === 'prepared'
            ? <Preview key={record.id} record={record} onSend={() => send(record)} onClose={() => decide(record, 'refuse')} />
            : <fieldset disabled={busy}><Proposal key={record.id} record={record} onDecide={(action, differences) => decide(record, action, differences)} /></fieldset>}
        </div>
      )}

      <Section title="Fichiers que l’IA peut aider à traiter">
        <DataTable
          head={['Fichier', 'Raison', 'Demander']}
          empty={data.available
            ? 'Aucun : le moteur a tout traduit, et aucune différence n’a été relevée par la validation.'
            : 'L’assistance IA n’existe pas encore pour ce langage cible : seuls Python et TypeScript sont pris en charge.'}
          rows={data.targets.map((t) => [
            <Mono>{t.path}</Mono>,
            <span className="text-xs">{t.messages.slice(0, 2).join(' ')}{t.messages.length > 2 ? ` (+${t.messages.length - 2})` : ''}</span>,
            <div className="flex flex-wrap gap-3 text-xs font-medium">
              {([t.kind, 'explain'] as const).map((kind) => (
                <button key={kind} type="button" disabled={busy || running || !status.ready} className="text-blue-700 dark:text-blue-400 hover:underline disabled:opacity-50" onClick={() => prepare(kind, t.path)}>
                  {{ translate: 'Une traduction', fix: 'Une correction', explain: 'Une explication' }[kind]}
                </button>
              ))}
            </div>,
          ])}
        />
      </Section>
      {data.accepted.length > 0 && (
        <Section title="Code d’IA présent dans la traduction">
          <DataTable
            head={['Fichier', 'Éléments', 'Modèle', 'Niveau vérifié', 'Retour arrière']}
            empty=""
            rows={data.accepted.map((a) => [
              <Mono>{a.path}</Mono>,
              <Mono>{a.elements.join(', ')}</Mono>,
              <Mono>{a.model}</Mono>,
              <span><Level level={a.level} />{a.failed.length > 0 && <span className={`block text-xs ${TONE.bad}`}>Accepté malgré des différences</span>}</span>,
              <button type="button" disabled={busy || running} className="text-xs font-medium text-blue-700 dark:text-blue-400 hover:underline disabled:opacity-50" onClick={() => void act(async () => { await callAi(id, 'rollback', { path: a.path }); setRecord(null); await load(); await onChanged(); })}>
                Retirer ce code
              </button>,
            ])}
          />
        </Section>
      )}
      <Section title="Historique">
        <DataTable
          head={['Date', 'Demande', 'Modèle', 'État', 'Niveau']}
          empty="Aucune demande conservée."
          rows={data.records.map((r) => [
            <button type="button" disabled={busy || running} className="text-left text-xs text-blue-700 dark:text-blue-400 hover:underline" onClick={() => show(r.id)}>{date(r.created_at)}</button>,
            <span className="text-xs">{KIND[r.kind]}, <Mono>{r.path}</Mono></span>,
            <span className="text-xs"><Mono>{r.destination.model}</Mono>{r.destination.remote ? ` (distant : ${r.destination.host})` : ' (local)'}</span>,
            <span className="text-xs">{STATE[r.state]}</span>,
            r.kind === 'explain' ? <span className="text-xs">—</span> : <Level level={r.level} />,
          ])}
        />
        {data.journal.length > 0 && (
          <>
            <details className="text-sm text-slate-700 dark:text-slate-300">
              <summary className="cursor-pointer">Journal des fournisseurs utilisés ({data.journal.length})</summary>
              <div className="mt-2">
                <DataTable
                  head={['Date', 'Événement', 'Fichier', 'Service', 'Jetons']}
                  empty=""
                  rows={data.journal.map((j) => [
                    date(j.at), EVENT[j.event] ?? j.event, <Mono>{j.path}</Mono>, `${j.provider}, ${j.model}, ${j.remote ? `distant (${j.host})` : 'local'}`,
                    j.input_tokens === null ? '—' : `${j.input_tokens} + ${j.output_tokens ?? 0}`,
                  ])}
                />
              </div>
            </details>
            <button type="button" disabled={busy || running} className="text-sm text-blue-700 dark:text-blue-400 hover:underline disabled:opacity-50" onClick={() => void act(async () => { await callAi(id, 'clear'); setRecord(null); await load(); })}>
              Effacer l’historique et le journal (le code accepté reste)
            </button>
          </>
        )}
      </Section>
    </div>
  );
}
