import { useEffect, useState } from 'react';
import { Boxes, CheckCircle2, FolderKanban, GitCompareArrows, History, ShieldCheck, ShieldOff } from 'lucide-react';
import { fetchHistory } from '../lib/api';
import type { Navigate, TranslationJobRecord } from '../types/api';
import { ErrorState, LoadingState } from '../components/StatusView';
import { Badge, CARD, Direction, PageHeader, RefreshButton, SECONDARY, StatCard } from '../components/ui';
import { LanguageGraph } from '../components/charts/LanguageGraph';
import { CompatGrid } from '../components/charts/CompatGrid';
import { RingChart } from '../components/charts/RingChart';
import { ActivityChart } from '../components/charts/ActivityChart';
import { suiteTotals } from '../lib/compat';
import { jobStatusLabel } from '../lib/history';
import { useEngine } from '../lib/useEngine';

const STATUS_TONE: Record<string, 'success' | 'muted' | 'danger' | 'warn'> = { completed: 'success', blocked: 'muted', error: 'danger' };

export function DashboardView({ onNavigate }: { onNavigate: Navigate }) {
  const engine = useEngine();
  const [jobs, setJobs] = useState<TranslationJobRecord[]>([]);
  const [historyState, setHistoryState] = useState<'loading' | 'error' | 'ready'>('loading');
  const [historyError, setHistoryError] = useState<string | undefined>();

  const loadHistory = () => {
    setHistoryState('loading');
    fetchHistory(200)
      .then((res) => {
        setJobs(res.jobs);
        setHistoryState('ready');
      })
      .catch((err: unknown) => {
        setHistoryError(err instanceof Error ? err.message : 'Historique illisible.');
        setHistoryState('error');
      });
  };

  useEffect(loadHistory, []);

  const refresh = () => {
    engine.reload();
    loadHistory();
  };

  if (engine.error) return <ErrorState message={engine.error} onRetry={refresh} />;
  if (!engine.data) return <LoadingState label="Chargement du tableau de bord…" />;

  const { health, capabilities, languages, matrix } = engine.data;
  const totals = suiteTotals(matrix);
  const tryDirection = (source: string, target: string) => onNavigate('translate', { source, target });

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        eyebrow="Tableau de bord"
        title="Ce que le moteur sait faire, aujourd’hui"
        description="Toutes les valeurs viennent de l’API locale : la matrice du moteur, la suite de conformité et la base SQLite."
        actions={<RefreshButton onClick={refresh} />}
      />

      <section
        data-demo-id="etat-general"
        aria-label="État général"
        className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-2xl border border-indigo-500/20 bg-gradient-to-r from-indigo-500/10 via-violet-500/10 to-teal-500/10 px-5 py-4 text-sm"
      >
        <span className="inline-flex items-center gap-2 font-semibold text-ink">
          <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
          Moteur {health.engine_version} prêt · IR {health.ir_schema_version}
        </span>
        <span className="inline-flex items-center gap-2 text-muted">
          {health.sandbox_isolation_available ? (
            <ShieldCheck className="h-4 w-4 text-success" aria-hidden="true" />
          ) : (
            <ShieldOff className="h-4 w-4 text-warn" aria-hidden="true" />
          )}
          Sandbox {health.sandbox_isolation_available ? 'disponible' : 'indisponible : exécutions refusées'}
        </span>
        <span className="text-muted">IA {health.ai_enabled ? `activée (${health.ai_provider})` : 'désactivée'}</span>
        <span className="text-muted">Appels réseau {health.network_calls_allowed ? 'autorisés' : 'interdits'}</span>
      </section>

      <section data-demo-id="indicateurs" aria-label="Indicateurs" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Sens de traduction"
          value={totals.directions}
          hint={<>déclarés par le moteur</>}
          icon={<GitCompareArrows className="h-4 w-4" />}
          tone="transform"
        />
        <StatCard
          label="Cas de conformité"
          value={
            <span>
              {totals.passed}
              <span className="text-sm font-normal text-muted"> / {totals.cases}</span>
            </span>
          }
          hint={
            totals.recordedAt
              ? `conformes à l’attendu, suite du ${new Date(totals.recordedAt).toLocaleDateString('fr-FR')}${totals.allCurrent ? '' : ' (en partie périmée)'}`
              : 'aucun résultat enregistré'
          }
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone={totals.allCurrent && totals.passed === totals.cases ? 'success' : 'warn'}
        />
        <StatCard
          label="Connecteurs de langage"
          value={capabilities.registered_languages}
          hint={`${languages.filter((l) => l.status === 'experimental').length} expérimentaux`}
          icon={<Boxes className="h-4 w-4" />}
        />
        <StatCard
          label="Projets · historique"
          value={
            <span>
              {health.persistence.projects_count} <span className="text-base font-normal text-muted">·</span> {health.persistence.jobs_count}
            </span>
          }
          hint="dans la base SQLite locale"
          icon={<FolderKanban className="h-4 w-4" />}
          tone="muted"
        />
      </section>

      <div data-demo-id="graphe-langages">
        <LanguageGraph matrix={matrix} languages={languages} onPick={tryDirection} />
      </div>

      <CompatGrid matrix={matrix} onTry={tryDirection} />

      <div className="grid gap-6 lg:grid-cols-2 xl:grid-cols-3">
        <RingChart matrix={matrix} />
        <ActivityChart
          jobs={jobs}
          state={historyState}
          error={historyError}
          empty={
            <div className="space-y-2">
              <p>
                <strong className="text-ink">Pas encore d’activité.</strong> Chaque demande de traduction est inscrite dans l’historique local :
                elle apparaîtra ici, jour par jour.
              </p>
              <button type="button" onClick={() => onNavigate('translate')} className={`${SECONDARY} px-3 py-1.5 text-xs`}>
                Faire une première traduction
              </button>
            </div>
          }
        />
        <section className={`${CARD} space-y-3 p-4 sm:p-5`} aria-labelledby="recent-title">
          <div className="flex items-center justify-between gap-2">
            <h2 id="recent-title" className="text-sm font-semibold text-ink">Dernières demandes</h2>
            <button type="button" onClick={() => onNavigate('history')} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
              <History className="h-3.5 w-3.5" aria-hidden="true" /> Tout l’historique
            </button>
          </div>
          {historyState === 'ready' && jobs.length === 0 ? (
            <p className="text-sm text-muted">L’historique est vide.</p>
          ) : (
            <ul className="divide-y divide-line">
              {jobs.slice(0, 6).map((job) => (
                <li key={job.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                  <Direction source={job.source_language} target={job.target_language} />
                  <span className="flex items-center gap-2">
                    <Badge tone={STATUS_TONE[job.status] ?? 'warn'}>{jobStatusLabel(job.status)}</Badge>
                    <time dateTime={job.created_at} className="tabular-nums text-muted">
                      {new Date(job.created_at).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })}
                    </time>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
