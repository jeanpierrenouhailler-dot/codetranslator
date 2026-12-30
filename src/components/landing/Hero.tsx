import { ChevronDown, Cpu, HardDrive, Sparkles } from 'lucide-react';
import type { Navigate } from '../../types/api';
import type { LandingStats } from '../../lib/landing';
import { HeroShowcase } from './HeroShowcase';
import { NavButton, goToSection } from './shared';

/** What the engine declares, in one line; nothing is shown that the engine did not say. */
function EngineFacts({ stats, state }: { stats: LandingStats | null; state: 'loading' | 'error' | 'ready' }) {
  if (state === 'loading') {
    return (
      <p role="status" className="text-xs text-muted">
        <span className="ct-pulse inline-block h-3 w-40 rounded bg-raised align-middle" aria-hidden="true" />
        <span className="sr-only">Lecture des sens de traduction du moteur…</span>
      </p>
    );
  }
  if (state === 'error' || !stats) {
    return <p className="text-xs text-muted">Le moteur local ne répond pas : les sens de traduction s’afficheront dès qu’il sera disponible.</p>;
  }
  return (
    <p className="text-xs text-muted">
      <span className="font-semibold text-ink">{stats.directions} sens de traduction</span> entre {stats.languages.length} langages
      {stats.allExperimental ? ', tous expérimentaux' : ''}.
    </p>
  );
}

const POINTS = [
  { icon: Cpu, text: 'Moteur déterministe' },
  { icon: Sparkles, text: 'IA facultative' },
  { icon: HardDrive, text: 'Vos projets restent sur votre machine' },
];

export function Hero({ onNavigate, stats, state }: { onNavigate: Navigate; stats: LandingStats | null; state: 'loading' | 'error' | 'ready' }) {
  return (
    <section aria-labelledby="landing-title" className="relative isolate overflow-hidden rounded-[2rem] border border-line bg-surface">
      <div aria-hidden="true" className="ct-hero-glow pointer-events-none absolute inset-0 -z-10" />
      <div aria-hidden="true" className="ct-grid-dots pointer-events-none absolute inset-0 -z-10 opacity-60 [mask-image:linear-gradient(to_bottom,black,transparent_70%)]" />

      <div className="space-y-10 px-5 py-10 sm:px-10 sm:py-14 lg:px-14 lg:py-16">
        <div className="ct-rise max-w-3xl space-y-6">
          <p className="inline-flex items-center gap-2 rounded-full border border-violet-500/30 bg-violet-500/10 px-3 py-1 text-xs font-semibold text-transform">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            Traduisez. Explorez. Comprenez.
          </p>
          <h1 id="landing-title" className="text-4xl font-bold leading-[1.08] tracking-tight text-ink sm:text-5xl lg:text-6xl [text-wrap:balance]">
            Le code change de langage.{' '}
            <span className="bg-gradient-to-r from-indigo-600 via-violet-600 to-indigo-500 bg-clip-text text-transparent dark:from-indigo-300 dark:via-violet-300 dark:to-indigo-200">
              Pas d’idée.
            </span>
          </h1>
          <p className="max-w-2xl text-lg leading-relaxed text-ink/80 [text-wrap:pretty]">
            Traduisez votre code, explorez ses transformations et comprenez ce qui se passe réellement derrière chaque ligne.
          </p>
          <p className="max-w-2xl text-sm leading-relaxed text-muted">
            Un moteur déterministe, une approche transparente et une IA facultative. Vos projets restent sur votre machine.
          </p>

          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
            <NavButton to="translate" onNavigate={onNavigate} variant="primary" size="lg" publicLabel="Installer CodeTranslator">
              Essayer CodeTranslator
            </NavButton>
            <button
              type="button"
              onClick={() => goToSection('fonctionnement')}
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-line bg-surface/80 px-5 py-3 text-sm font-semibold text-ink transition hover:border-indigo-400 hover:bg-raised sm:text-base"
            >
              Découvrir comment ça marche
              <ChevronDown className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <ul className="flex flex-wrap gap-x-5 gap-y-2" aria-label="En bref">
            {POINTS.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-1.5 text-xs font-medium text-muted">
                <Icon className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                {text}
              </li>
            ))}
          </ul>
          <EngineFacts stats={stats} state={state} />
        </div>

        <HeroShowcase />
      </div>
    </section>
  );
}
