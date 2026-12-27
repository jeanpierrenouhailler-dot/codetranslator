import { useCallback, useEffect, useState } from 'react';
import { fetchCapabilities, fetchCompatibility, fetchHealth, fetchLanguages } from './api';
import type { CompatibilityEntry, EngineCapabilities, HealthResponse, LanguageAdapterInfo } from '../types/api';

export interface EngineData {
  health: HealthResponse;
  capabilities: EngineCapabilities;
  languages: LanguageAdapterInfo[];
  matrix: CompatibilityEntry[];
}

// One request set for every screen of a session (health excepted, see below); "Actualiser" asks again.
let cache: EngineData | null = null;
let pending: Promise<EngineData> | null = null;

function load(force: boolean): Promise<EngineData> {
  if (cache && !force) return Promise.resolve(cache);
  if (pending && !force) return pending;
  pending = Promise.all([fetchHealth(), fetchCapabilities(), fetchLanguages(), fetchCompatibility()])
    .then(([health, capabilities, languages, compatibility]) => {
      cache = { health, capabilities, languages: languages.languages, matrix: compatibility.matrix };
      return cache;
    })
    .finally(() => {
      pending = null;
    });
  return pending;
}

/** What the engine declares: health, capabilities, connectors and the compatibility matrix. */
export function useEngine(): { data: EngineData | null; error: string | null; loading: boolean; reload: () => void } {
  const [data, setData] = useState<EngineData | null>(cache);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(cache === null);

  const run = useCallback((force: boolean) => {
    setLoading(true);
    setError(null);
    load(force)
      .then(setData)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Impossible de contacter l’API locale.'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    run(false);
    // The matrix and the connectors only change with the engine; the counters of /health change
    // with every project and translation: they are read again each time a screen opens.
    if (!cache) return;
    let live = true;
    fetchHealth()
      .then((health) => {
        if (!live || !cache) return;
        cache = { ...cache, health };
        setData(cache);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [run]);

  return { data, error, loading, reload: () => run(true) };
}
