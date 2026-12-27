import { ArrowRight, BookOpen, Code2, Cpu, Database, FolderKanban, Shield } from 'lucide-react';
import type { Navigate } from '../types/api';
import { FlowDiagram } from '../components/Pipeline';
import { Badge, CARD, LanguageDot } from '../components/ui';
import { ErrorState } from '../components/StatusView';
import { availableDirections, groupBy } from '../lib/compat';
import { languageColor, languageName } from '../lib/languages';
import { useEngine } from '../lib/useEngine';

const ACTIONS = [
  {
    id: 'translate' as const,
    icon: Code2,
    title: 'Traduire du code',
    text: 'Collez un fichier, choisissez la cible, lisez le résultat vérifié.',
    tone: 'from-indigo-600 to-indigo-500',
  },
  {
    id: 'projects' as const,
    icon: FolderKanban,
    title: 'Explorer un projet',
    text: 'Importez un dossier : graphe des dépendances, traduction, export.',
    tone: 'from-violet-600 to-violet-500',
  },
  {
    id: 'learn' as const,
    icon: BookOpen,
    title: 'Comprendre une traduction',
    text: 'Un parcours guidé : étapes, refus expliqués, comparaison en sandbox.',
    tone: 'from-teal-600 to-teal-500',
  },
];

const PRINCIPLES = [
  { icon: Cpu, title: 'Sans IA', text: 'Le moteur est déterministe. Une IA locale peut aider sur un projet, seulement si vous l’activez.' },
  { icon: Shield, title: 'Refuser plutôt que deviner', text: 'Une construction hors du sous-ensemble est bloquée et expliquée, jamais approximée.' },
  { icon: Database, title: 'Tout reste ici', text: 'Projets, historique et réglages vivent dans une base SQLite locale.' },
];

export function HomeView({ onNavigate }: { onNavigate: Navigate }) {
  const { data, error, loading, reload } = useEngine();
  const directions = data ? availableDirections(data.matrix) : [];
  const groups = data ? groupBy(data.matrix, 'target') : [];
  const allExperimental = directions.length > 0 && directions.every((d) => d.status === 'experimental');

  return (
    <div className="mx-auto max-w-6xl space-y-12">
      <section className="relative overflow-hidden rounded-3xl border border-line bg-surface px-6 py-10 sm:px-10 sm:py-14">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-gradient-to-br from-indigo-500/20 to-violet-500/20 blur-3xl"
        />
        <div className="relative max-w-3xl space-y-5">
          <p className="text-xs font-semibold uppercase tracking-wider text-transform">Atelier local de traduction de code</p>
          <h1 className="text-4xl font-semibold tracking-tight text-ink sm:text-5xl [text-wrap:balance]">
            Le code change de langage. <span className="bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-transparent dark:from-indigo-300 dark:to-violet-300">Pas d’idée.</span>
          </h1>
          <p className="max-w-2xl text-base leading-relaxed text-muted">
            Un moteur déterministe lit votre programme, le transforme en une représentation intermédiaire, écrit le même programme dans
            un autre langage et le fait vérifier par l’outil de la cible. Ce qu’il ne sait pas traduire fidèlement, il le refuse et
            l’explique.
          </p>
        </div>
        <ul className="relative mt-8 grid gap-3 md:grid-cols-3">
          {ACTIONS.map((action) => {
            const Icon = action.icon;
            return (
              <li key={action.id}>
                <button
                  type="button"
                  onClick={() => onNavigate(action.id)}
                  className="group flex h-full w-full items-start gap-3 rounded-2xl border border-line bg-canvas/60 p-4 text-left transition hover:-translate-y-0.5 hover:border-indigo-400 hover:shadow-md motion-reduce:hover:translate-y-0"
                >
                  <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br ${action.tone} text-white`} aria-hidden="true">
                    <Icon className="h-5 w-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="flex items-center gap-1 text-sm font-semibold text-ink">
                      {action.title}
                      <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
                    </span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-muted">{action.text}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="flow-title" className="space-y-4">
        <h2 id="flow-title" className="text-base font-semibold text-ink">Le chemin d’une traduction</h2>
        <div className={`${CARD} p-5 sm:p-6`}>
          <FlowDiagram />
        </div>
      </section>

      <section aria-labelledby="directions-title" className="space-y-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="directions-title" className="text-base font-semibold text-ink">
            Sens de traduction, par langage cible
          </h2>
          {data && (
            <p className="flex items-center gap-2 text-xs text-muted">
              {directions.length} sens déclarés par le moteur {allExperimental && <Badge tone="warn">tous expérimentaux</Badge>}
            </p>
          )}
        </div>
        {error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : loading && !data ? (
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Chargement des sens">
            {[0, 1, 2, 3].map((i) => (
              <li key={i} className="ct-pulse h-24 rounded-2xl bg-raised" />
            ))}
          </ul>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {groups.map((group, index) => (
              <li
                key={group.language}
                className={`${index === 0 ? 'sm:col-span-2 ' : ''}${CARD} relative space-y-3 overflow-hidden p-4`}
              >
                <span aria-hidden="true" className="absolute inset-x-0 top-0 h-1" style={{ background: languageColor(group.language) }} />
                <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <LanguageDot id={group.language} />
                  Vers {languageName(group.language)}
                  <span className="ml-auto text-xs font-normal text-muted">{group.others.length} sens</span>
                </h3>
                <ul className="flex flex-wrap gap-1.5" aria-label={`Langages traduits vers ${languageName(group.language)}`}>
                  {group.others.map((source) => (
                    <li key={source}>
                      <button
                        type="button"
                        onClick={() => onNavigate('translate', { source, target: group.language })}
                        title={`Essayer ${languageName(source)} → ${languageName(group.language)}`}
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-0.5 text-xs font-medium text-ink hover:border-indigo-400"
                      >
                        <LanguageDot id={source} size={8} />
                        {languageName(source)}
                      </button>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Principes" className="grid gap-4 sm:grid-cols-3">
        {PRINCIPLES.map((item) => {
          const Icon = item.icon;
          return (
            <article key={item.title} className={`${CARD} space-y-2 p-5`}>
              <div className="flex items-center gap-2.5 text-ink">
                <Icon className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
                <h2 className="text-sm font-semibold">{item.title}</h2>
              </div>
              <p className="text-sm leading-relaxed text-muted">{item.text}</p>
            </article>
          );
        })}
      </section>
    </div>
  );
}
