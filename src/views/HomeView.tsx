import { useEffect, useState } from 'react';
import type { Navigate, UpdateState } from '../types/api';
import { fetchUpdates } from '../lib/api';
import { frenchDay } from '../lib/updates';
import { useEngine } from '../lib/useEngine';
import { Landing } from '../components/landing/Landing';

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
  const version = updates ? { number: updates.installed.version, date: frenchDay(updates.installed.released_on) } : null;
  const engine = data ? { matrix: data.matrix, languages: data.languages, irVersion: data.health.ir_schema_version } : null;

  return <Landing engine={engine} state={state} error={error} onRetry={reload} version={version} onNavigate={onNavigate} />;
}
