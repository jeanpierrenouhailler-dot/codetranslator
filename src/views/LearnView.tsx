import { useEffect, useState } from 'react';
import { ArrowRight, Check, Circle, EyeOff, RotateCcw, Sparkles } from 'lucide-react';
import type { Navigate } from '../types/api';
import { FlowDiagram } from '../components/Pipeline';
import { Badge, CARD, LanguageDot, PageHeader, SECONDARY } from '../components/ui';
import { MILESTONES, type MilestoneId, loadProgress, nextMilestone, onProgressChange, resetProgress, setPathHidden } from '../lib/progress';
import { availableDirections, directionLabel } from '../lib/compat';
import { DIRECTION_SCOPE, PLATFORM_SCOPE } from '../lib/scope';
import { useEngine } from '../lib/useEngine';

type Stage = 'Comprendre' | 'Explorer' | 'Approfondir';

const PATH: Array<{ title: string; text: string; action: string; go: Parameters<Navigate>; milestone: MilestoneId; stage: Stage }> = [
  {
    title: 'Traduire un premier exemple',
    text: 'Ouvrez l’espace de traduction : un exemple est déjà chargé. Cliquez sur « Traduire » et regardez les cinq étapes s’allumer.',
    action: 'Traduire un exemple',
    go: ['translate', { source: 'python', target: 'typescript' }],
    milestone: 'first_translation',
    stage: 'Comprendre',
  },
  {
    title: 'Suivre une transformation',
    text: 'Sous le résultat, « Ligne par ligne » : cliquez une instruction du source, sa forme dans la cible s’allume, avec ce qui a changé et pourquoi.',
    action: 'Ouvrir l’espace',
    go: ['translate', { source: 'python', target: 'typescript' }],
    milestone: 'comparison_seen',
    stage: 'Comprendre',
  },
  {
    title: 'Voir un refus expliqué',
    text: 'Chargez « Exemple refusé » : une construction hors du sous-ensemble. Le moteur ne devine pas, il bloque et dit pourquoi.',
    action: 'Essayer le refus',
    go: ['translate', { source: 'python', target: 'typescript' }],
    milestone: 'blocked_read',
    stage: 'Comprendre',
  },
  {
    title: 'Décortiquer un diagnostic',
    text: 'Sur un diagnostic, « Comprendre » ouvre un panneau qui sépare ce que dit le moteur de l’explication générale.',
    action: 'Ouvrir l’espace',
    go: ['translate'],
    milestone: 'diagnostic_understood',
    stage: 'Comprendre',
  },
  {
    title: 'Explorer l’IR',
    text: 'Après une traduction, « Explorer l’IR » montre la représentation intermédiaire réelle, de la vue simple à la vue experte.',
    action: 'Ouvrir l’espace',
    go: ['translate'],
    milestone: 'ir_seen',
    stage: 'Explorer',
  },
  {
    title: 'Changer de langages',
    text: 'Choisissez d’autres sources et cibles : les couples indisponibles sont barrés, avec la raison.',
    action: 'Explorer les sens',
    go: ['dashboard'],
    milestone: 'three_directions',
    stage: 'Explorer',
  },
  {
    title: 'Explorer un projet',
    text: 'Importez un projet de démonstration, onglet « Dépendances » : sélectionnez un fichier pour voir son rôle et ce qui dépend de lui.',
    action: 'Aller aux projets',
    go: ['projects'],
    milestone: 'graph_explored',
    stage: 'Explorer',
  },
  {
    title: 'Expérimenter au laboratoire',
    text: 'Modifiez un petit exemple, changez de cible, traduisez : le vrai moteur répond, rien n’est exécuté dans le navigateur.',
    action: 'Ouvrir le laboratoire',
    go: ['lab'],
    milestone: 'lab_tried',
    stage: 'Approfondir',
  },
  {
    title: 'Comparer les comportements',
    text: 'Après une traduction réussie, « Comparer les comportements » exécute source et cible dans la sandbox avec les mêmes appels.',
    action: 'Ouvrir l’espace',
    go: ['translate'],
    milestone: 'sandbox_compared',
    stage: 'Approfondir',
  },
];

const STAGES: Stage[] = ['Comprendre', 'Explorer', 'Approfondir'];

export function LearnView({ onNavigate }: { onNavigate: Navigate }) {
  const [progress, setProgress] = useState(loadProgress);
  const { data } = useEngine();
  useEffect(() => onProgressChange(() => setProgress(loadProgress())), []);
  const done = new Set(progress.done);
  const next = nextMilestone(progress);
  const directions = data ? availableDirections(data.matrix) : [];

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <PageHeader
        eyebrow="Découvrir"
        title="Comprendre une traduction, pas à pas"
        description="Un parcours court pour voir comment le moteur travaille : ce qu’il traduit, ce qu’il refuse, et comment on le vérifie. Rien n’est noté : les étapes cochées restent dans ce navigateur."
      />

      <section data-demo-id="chemin-traduction" className={`${CARD} p-5`} aria-label="Le chemin d’une traduction">
        <FlowDiagram />
      </section>

      {progress.hidden ? (
        <section className={`${CARD} flex flex-wrap items-center justify-between gap-3 p-4`} aria-label="Parcours masqué">
          <p className="text-sm text-muted">Le parcours et ses notes de découverte sont masqués. Vos étapes restent gardées dans ce navigateur.</p>
          <button type="button" onClick={() => setPathHidden(false)} className={`${SECONDARY} text-xs`}>
            Reprendre le parcours
          </button>
        </section>
      ) : (
        <>
          <section data-demo-id="parcours" aria-labelledby="path-title" className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="path-title" className="text-base font-semibold text-ink">Le parcours</h2>
              <p className="flex flex-wrap items-center gap-3 text-xs text-muted">
                <span aria-live="polite">{done.size} sur {MILESTONES.length} petites réussites</span>
                {done.size > 0 && (
                  <button type="button" onClick={resetProgress} className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
                    <RotateCcw className="h-3 w-3" aria-hidden="true" /> Recommencer
                  </button>
                )}
                <button type="button" onClick={() => setPathHidden(true)} className="inline-flex items-center gap-1 font-medium text-muted hover:text-ink hover:underline">
                  <EyeOff className="h-3 w-3" aria-hidden="true" /> Masquer le parcours
                </button>
              </p>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-raised" aria-hidden="true">
              <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 via-violet-500 to-teal-500 transition-all" style={{ width: `${(done.size / MILESTONES.length) * 100}%` }} />
            </div>
            {next && (
              <p className="text-xs text-muted">
                <span className="font-semibold text-ink">Suggestion, d’après ce que vous avez déjà fait : </span>
                {next.hint}
              </p>
            )}
            {STAGES.map((stage) => (
              <div key={stage} className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-transform">{stage}</h3>
                <ol className="grid gap-3 md:grid-cols-2">
                  {PATH.filter((step) => step.stage === stage).map((step) => {
                    const i = PATH.indexOf(step);
                    const ok = done.has(step.milestone);
                    const milestone = MILESTONES.find((m) => m.id === step.milestone)!;
                    return (
                      <li key={step.title} className={`${CARD} flex gap-3 p-4 ${ok ? 'border-teal-500/40' : ''}`}>
                        <span
                          className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-xs font-semibold ${ok ? 'bg-teal-500 text-white' : 'bg-raised text-muted'}`}
                          aria-hidden="true"
                        >
                          {ok ? <Check className="h-4 w-4" /> : i + 1}
                        </span>
                        <div className="min-w-0 space-y-1.5">
                          <h4 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">
                            {step.title}
                            {ok ? <Badge tone="success">{milestone.title}</Badge> : <span className="sr-only">(à faire)</span>}
                          </h4>
                          <p className="text-xs leading-relaxed text-muted">{step.text}</p>
                          <button type="button" onClick={() => onNavigate(...step.go)} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
                            {step.action} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              </div>
            ))}
          </section>

      <section aria-labelledby="wins-title" className={`${CARD} space-y-3 p-5`}>
        <h2 id="wins-title" className="flex items-center gap-2 text-sm font-semibold text-ink">
          <Sparkles className="h-4 w-4 text-transform" aria-hidden="true" /> Petites réussites
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {MILESTONES.map((m) => {
            const ok = done.has(m.id);
            return (
              <li key={m.id} className={`flex items-start gap-2 rounded-xl p-2.5 text-xs ${ok ? 'bg-teal-500/10' : 'bg-raised'}`}>
                {ok ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" /> : <Circle className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden="true" />}
                <span>
                  <span className="block font-semibold text-ink">
                    {m.title}
                    <span className="sr-only">{ok ? ' : obtenue' : ' : pas encore'}</span>
                  </span>
                  <span className="text-muted">{m.hint}</span>
                  {m.id === 'three_directions' && !ok && progress.directions.length > 0 && (
                    <span className="block text-muted">Déjà {progress.directions.length} sur 3.</span>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      </section>

        </>
      )}

      {directions.length > 0 && (
        <section aria-labelledby="scope-title" className="space-y-3">
          <h2 id="scope-title" className="text-base font-semibold text-ink">Ce que couvre chaque sens</h2>
          <p className="text-sm text-muted">
            Chaque sens traduit un sous-ensemble de ses deux langages. Le nombre de cas vérifiés de chacun est dans la matrice du tableau de
            bord.
          </p>
          <ul className="grid gap-2 md:grid-cols-2">
            {directions.map((d) => (
              <li key={`${d.source}-${d.target}`} className={`${CARD} space-y-1 p-3`}>
                <button
                  type="button"
                  onClick={() => onNavigate('translate', { source: d.source, target: d.target })}
                  className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink hover:text-accent"
                >
                  <LanguageDot id={d.source} size={8} />
                  {directionLabel(d.source, d.target)}
                  <LanguageDot id={d.target} size={8} />
                </button>
                <p className="text-xs leading-relaxed text-muted">{DIRECTION_SCOPE[`${d.source}->${d.target}`] ?? 'Voir les limitations du connecteur dans l’état du moteur.'}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="platform-title" className="space-y-3">
        <h2 id="platform-title" className="text-base font-semibold text-ink">Autour du moteur</h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          {PLATFORM_SCOPE.map((p) => (
            <li key={p.name} className={`${CARD} space-y-1 p-3`}>
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">
                {p.name} <Badge tone={p.state === 'Opérationnel' ? 'success' : 'warn'}>{p.state}</Badge>
              </p>
              <p className="text-xs leading-relaxed text-muted">{p.note}</p>
            </li>
          ))}
        </ul>
        <button type="button" onClick={() => onNavigate('engine')} className={`${SECONDARY} text-xs`}>
          Voir l’état du moteur
        </button>
      </section>
    </div>
  );
}
