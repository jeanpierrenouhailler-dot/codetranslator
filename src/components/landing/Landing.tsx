import type { CompatibilityEntry, LanguageAdapterInfo, Navigate } from '../../types/api';
import { landingStats } from '../../lib/landing';
import { Hero } from './Hero';
import { HowItWorks } from './HowItWorks';
import { TutorialVideo } from './TutorialVideo';
import { Experiences } from './Experiences';
import { Audiences, Commitments } from './Values';
import { LanguagesShowcase } from './LanguagesShowcase';
import { Faq, LandingFooter, OpenSource } from './OpenSource';
import { goToSection } from './shared';

const ON_THIS_PAGE = [
  { id: 'fonctionnement', label: 'Fonctionnement' },
  { id: 'tutoriel', label: 'Tutoriel vidéo' },
  { id: 'experiences', label: 'Expériences' },
  { id: 'approche', label: 'Approche' },
  { id: 'langages', label: 'Langages' },
  { id: 'pour-qui', label: 'Pour qui ?' },
  { id: 'open-source', label: 'Open source' },
  { id: 'faq', label: 'FAQ' },
];

export interface LandingEngine {
  matrix: CompatibilityEntry[];
  languages: Pick<LanguageAdapterInfo, 'language_id'>[];
  irVersion: string | null;
}

/**
 * The sections of the home page, in order. The application (HomeView) gives it what the local engine answers; the
 * public site (src/site) gives it a snapshot of the engine, inside <PublicSite.Provider value>.
 */
export function Landing({
  engine,
  state,
  error = null,
  onRetry,
  version,
  onNavigate,
  snapshot,
}: {
  engine: LandingEngine | null;
  state: 'loading' | 'error' | 'ready';
  error?: string | null;
  onRetry: () => void;
  version: { number: string; date: string | null } | null;
  onNavigate: Navigate;
  snapshot?: { engineVersion: string; release: string };
}) {
  const stats = engine ? landingStats(engine.matrix, engine.languages) : null;
  return (
    <div className="mx-auto max-w-6xl space-y-20 pb-8 sm:space-y-28">
      <div className="space-y-5">
        <Hero onNavigate={onNavigate} stats={stats} state={state} />
        <nav aria-label="Sur cette page" className="flex flex-wrap justify-center gap-2">
          {ON_THIS_PAGE.map((item) => (
            <a
              key={item.id}
              href={`#${item.id}`}
              onClick={(e) => {
                e.preventDefault();
                goToSection(item.id);
              }}
              className="rounded-full border border-line bg-surface px-3.5 py-1.5 text-xs font-medium text-muted transition-colors hover:border-indigo-400 hover:text-ink"
            >
              {item.label}
            </a>
          ))}
        </nav>
      </div>
      <HowItWorks irVersion={engine?.irVersion ?? null} onNavigate={onNavigate} />
      <TutorialVideo />
      <Experiences onNavigate={onNavigate} />
      <Commitments />
      <LanguagesShowcase matrix={engine?.matrix ?? []} stats={stats} state={state} error={error} onRetry={onRetry} onNavigate={onNavigate} snapshot={snapshot} />
      <Audiences />
      <OpenSource />
      <Faq />
      <LandingFooter version={version} />
    </div>
  );
}
