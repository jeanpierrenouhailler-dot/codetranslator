import { useEffect, useState } from 'react';
import { Boxes, Brain, CheckCircle2, Cpu, Database, ShieldCheck, ShieldOff, Wifi, WifiOff } from 'lucide-react';
import type { ReactNode } from 'react';
import { ErrorState, LoadingState } from '../components/StatusView';
import { fetchSandbox } from '../lib/api';
import { CompatibilityMatrix } from '../components/CompatibilityMatrix';
import { SandboxPanel } from '../components/ValidationReport';
import { Badge, CARD, LanguageDot, PageHeader, RefreshButton } from '../components/ui';
import type { SandboxStatus } from '../types/validation';
import { suiteTotals, targetsOf, sourcesOf } from '../lib/compat';
import { languageName, scopeOf } from '../lib/languages';
import { useEngine } from '../lib/useEngine';
import { UnderstandButton } from '../components/Understand';
import { understandLimitation } from '../lib/understand';

type Tone = 'success' | 'warn' | 'danger' | 'muted';

function StateCard({ icon, title, tone, state, children }: { icon: ReactNode; title: string; tone: Tone; state: string; children: ReactNode }) {
  const ring = { success: 'text-success bg-teal-500/10', warn: 'text-warn bg-amber-500/10', danger: 'text-danger bg-red-500/10', muted: 'text-muted bg-raised' }[tone];
  return (
    <article className={`${CARD} flex gap-3 p-4`}>
      <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${ring}`} aria-hidden="true">{icon}</span>
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <Badge tone={tone}>{state}</Badge>
        </div>
        <p className="text-xs leading-relaxed text-muted">{children}</p>
      </div>
    </article>
  );
}

export function EngineStatusView() {
  const engine = useEngine();
  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [sandboxError, setSandboxError] = useState<string | null>(null);

  const loadSandbox = () => {
    setSandboxError(null);
    fetchSandbox()
      .then(setSandbox)
      .catch((err: unknown) => setSandboxError(err instanceof Error ? err.message : 'Sandbox illisible.'));
  };
  useEffect(loadSandbox, []);

  if (engine.error) return <ErrorState message={engine.error} onRetry={engine.reload} />;
  if (!engine.data) return <LoadingState label="Interrogation de l’état du moteur…" />;
  const { health, capabilities: caps, languages, matrix } = engine.data;
  const totals = suiteTotals(matrix);
  const activeBackend = sandbox?.backends.find((b) => b.available);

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
    <div className="mx-auto max-w-6xl space-y-6">
      <PageHeader
        eyebrow="Suivi"
        title="État du moteur"
        description="D’abord l’essentiel, en clair. Toutes les valeurs techniques restent dans « Détails techniques »."
        actions={
          <RefreshButton
            onClick={() => {
              engine.reload();
              loadSandbox();
            }}
          />
        }
      />

      <section data-demo-id="etat-moteur-resume" aria-label="Résumé" className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        <StateCard icon={<Cpu className="h-5 w-5" />} title="Moteur de traduction" tone="success" state="Prêt">
          Version {health.engine_version}, IR {health.ir_schema_version}. Il traduit sans IA, de façon déterministe : le même code donne
          toujours la même traduction.
        </StateCard>
        <StateCard
          icon={<CheckCircle2 className="h-5 w-5" />}
          title="Conformité"
          tone={totals.allCurrent && totals.passed === totals.cases ? 'success' : 'warn'}
          state={totals.allCurrent ? 'À jour' : 'Périmée'}
        >
          {totals.passed} cas sur {totals.cases} se comportent comme le catalogue l’attend, sur {totals.directions} sens
          {totals.recordedAt ? ` (suite du ${new Date(totals.recordedAt).toLocaleDateString('fr-FR')})` : ''}. Tous les sens restent
          expérimentaux.
        </StateCard>
        <StateCard
          icon={health.sandbox_isolation_available ? <ShieldCheck className="h-5 w-5" /> : <ShieldOff className="h-5 w-5" />}
          title="Sandbox"
          tone={health.sandbox_isolation_available ? 'success' : 'warn'}
          state={health.sandbox_isolation_available ? 'Disponible' : 'Indisponible'}
        >
          {health.sandbox_isolation_available
            ? `Le code est exécuté isolé${activeBackend ? ` par ${activeBackend.name}` : ''} pour comparer source et cible.`
            : 'Aucune exécution n’est autorisée sur cette machine : la comparaison des comportements est refusée.'}
        </StateCard>
        <StateCard icon={<Brain className="h-5 w-5" />} title="Assistance IA" tone="muted" state={health.ai_enabled ? 'Activée' : 'Désactivée'}>
          {health.ai_enabled
            ? `Fournisseur : ${health.ai_provider}. Elle ne propose du code que dans un projet, et rien n’est intégré sans votre accord.`
            : 'Facultative : le moteur n’en a pas besoin. Elle s’active dans les paramètres.'}
        </StateCard>
        <StateCard icon={<Database className="h-5 w-5" />} title="Données locales" tone={health.persistence.ready ? 'success' : 'danger'} state={health.persistence.ready ? 'Prête' : 'Indisponible'}>
          Base {health.persistence.engine} : {health.persistence.projects_count} projet{health.persistence.projects_count > 1 ? 's' : ''},{' '}
          {health.persistence.jobs_count} entrée{health.persistence.jobs_count > 1 ? 's' : ''} d’historique.
        </StateCard>
        <StateCard
          icon={health.network_calls_allowed ? <Wifi className="h-5 w-5" /> : <WifiOff className="h-5 w-5" />}
          title="Réseau"
          tone={health.network_calls_allowed ? 'warn' : 'success'}
          state={health.network_calls_allowed ? 'Autorisé' : 'Coupé'}
        >
          {health.network_calls_allowed ? 'Des appels réseau sortants sont permis.' : 'Le serveur n’émet aucun appel réseau sortant par défaut.'}
        </StateCard>
      </section>

      <section data-demo-id="connecteurs" aria-labelledby="connectors-title" className="space-y-3">
        <h2 id="connectors-title" className="flex items-center gap-2 text-sm font-semibold text-ink">
          <Boxes className="h-4 w-4 text-accent" aria-hidden="true" /> Connecteurs de langage ({languages.length})
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {languages.map((lang) => {
            const out = targetsOf(matrix, lang.language_id);
            const into = sourcesOf(matrix, lang.language_id);
            return (
              <li key={lang.language_id} className={`${CARD} space-y-1.5 p-3`}>
                <div className="flex items-center gap-2">
                  <LanguageDot id={lang.language_id} />
                  <span className="text-sm font-semibold text-ink">{languageName(lang.language_id)}</span>
                  <span className="font-mono text-[10px] text-muted">{lang.file_extensions.join(' ')}</span>
                  <Badge tone="warn">{lang.status === 'experimental' ? 'expérimental' : lang.status}</Badge>
                </div>
                {scopeOf(lang.display_name) && <p className="text-[11px] text-muted">{scopeOf(lang.display_name)}</p>}
                <p className="text-xs text-muted">
                  {out.length ? <>Vers {out.map(languageName).join(', ')}. </> : null}
                  {into.length ? <>Depuis {into.map(languageName).join(', ')}.</> : null}
                  {!out.length && !into.length ? 'Aucun sens de traduction.' : null}
                </p>
              </li>
            );
          })}
        </ul>
      </section>

      <details className={`${CARD} group p-4 sm:p-5`}>
        <summary className="cursor-pointer select-none text-sm font-semibold text-ink">
          Détails techniques
          <span className="ml-2 text-xs font-normal text-muted">propriétés, sandbox, matrice par construction, limitations déclarées</span>
        </summary>
        <div className="mt-5 space-y-6">
          <div className="relative overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-line text-xs font-medium text-muted">
                  <th className="px-4 py-3">Propriété</th>
                  <th className="px-4 py-3">Valeur réelle</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map(([label, value]) => (
                  <tr key={label}>
                    <td className="px-4 py-2.5 text-muted">{label}</td>
                    <td className="px-4 py-2.5 font-mono text-xs text-ink">{value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <section className="space-y-2">
            <h3 className="text-sm font-semibold text-ink">Exécution isolée</h3>
            {sandboxError ? (
              <ErrorState message={sandboxError} onRetry={loadSandbox} />
            ) : sandbox ? (
              <SandboxPanel status={sandbox} />
            ) : (
              <p className="text-sm text-muted">Vérification de la sandbox…</p>
            )}
          </section>

          <section className="space-y-3">
            <h3 className="text-sm font-semibold text-ink">Matrice de compatibilité vérifiée</h3>
            <p className="text-xs text-muted">
              Chaque état vient de la suite de conformité (<code className="font-mono">python3 -m engine.conformance.suite</code>), exécutée en
              sandbox sur des entrées générées. Rien n’est déclaré à la main.
            </p>
            <CompatibilityMatrix entries={matrix} />
          </section>

          <section className="space-y-4">
            <h3 className="text-sm font-semibold text-ink">Limitations déclarées des connecteurs</h3>
            {languages.map((lang) => (
              <div key={lang.language_id} className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="font-medium text-ink">{lang.display_name}</span>
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-warn">
                      {lang.status} · conformité de l’ensemble du langage : {lang.conformance_verified ? 'oui' : 'non'}
                    </span>
                    <UnderstandButton build={() => understandLimitation(lang)} label="Comprendre ces limites" />
                  </span>
                </div>
                <ul className="list-disc space-y-1 break-words pl-5 text-xs text-muted">
                  {lang.limitations.map((lim) => (
                    <li key={lim}>{lim}</li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        </div>
      </details>
    </div>
  );
}
