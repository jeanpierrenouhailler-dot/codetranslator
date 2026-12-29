import { useEffect, useState } from 'react';
import type { Navigate, UpdateState } from '../types/api';
import { fetchUpdates } from '../lib/api';
import { landingStats } from '../lib/landing';
import { frenchDay } from '../lib/updates';
import { useEngine } from '../lib/useEngine';
import { Hero } from '../components/landing/Hero';
import { HowItWorks } from '../components/landing/HowItWorks';
import { Experiences } from '../components/landing/Experiences';
import { Audiences, Commitments } from '../components/landing/Values';
import { LanguagesShowcase } from '../components/landing/LanguagesShowcase';
import { Faq, LandingFooter, OpenSource } from '../components/landing/OpenSource';
import { goToSection } from '../components/landing/shared';

const ON_THIS_PAGE = [
  { id: 'fonctionnement', label: 'Fonctionnement' },
  { id: 'experiences', label: 'Expériences' },
  { id: 'approche', label: 'Approche' },
  { id: 'langages', label: 'Langages' },
  { id: 'pour-qui', label: 'Pour qui ?' },
  { id: 'open-source', label: 'Open source' },
  { id: 'faq', label: 'FAQ' },
];

/**
 * The home page: what CodeTranslator is, how it works and where to start. Every figure about
 * languages comes from the engine (useEngine); every action opens a screen of the application.
 */
export function HomeView({ onNavigate }: { onNavigate: Navigate }) {
  const { data, error, loading, reload } = useEngine();
  const [updates, setUpdates] = useState<UpdateState | null>(null);

  useEffect(() => {
    let live = true;
    fetchUpdates()
      .then((state) => live && setUpdates(state))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  const state: 'loading' | 'error' | 'ready' = error ? 'error' : loading && !data ? 'loading' : data ? 'ready' : 'loading';
  const stats = data ? landingStats(data.matrix, data.languages) : null;
  const version = updates ? { number: updates.installed.version, date: frenchDay(updates.installed.released_on) } : null;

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
      <HowItWorks irVersion={data?.health.ir_schema_version ?? null} onNavigate={onNavigate} />
      <Experiences onNavigate={onNavigate} />
      <Commitments />
      <LanguagesShowcase matrix={data?.matrix ?? []} stats={stats} state={state} error={error} onRetry={reload} onNavigate={onNavigate} />
      <Audiences />
      <OpenSource />
      <Faq />
      <LandingFooter version={version} />
    </div>
  );
}
