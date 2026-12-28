import { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw } from 'lucide-react';
import { checkUpdates, fetchUpdates, updateSettings } from '../lib/api';
import { frenchDay, frenchMoment, installCommands, summarize } from '../lib/updates';
import type { AppSettings, UpdateState } from '../types/api';
import { NoticeBanner } from './StatusView';

/**
 * Settings, "Version": the installed version and its release date, the last check, a button to check now and
 * the daily automatic check (off by default). Nothing is ever downloaded or installed from here.
 */
export function VersionSettings({ onSettings }: { onSettings: (settings: AppSettings) => void }) {
  const [state, setState] = useState<UpdateState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    void fetchUpdates()
      .then(setState)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Lecture de la version impossible.'));
  }, []);

  const check = async () => {
    setChecking(true);
    setError(null);
    try {
      setState(await checkUpdates());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Vérification impossible.');
    } finally {
      setChecking(false);
    }
  };

  const toggle = async (automatic: boolean) => {
    setSaving(true);
    setError(null);
    try {
      const res = await updateSettings({ update_check_automatic: automatic });
      onSettings(res.settings);
      setState(await fetchUpdates());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Réglage non enregistré.');
    } finally {
      setSaving(false);
    }
  };

  const summary = summarize(state?.last_check ?? null);
  const commands = state ? installCommands(state) : [];
  const released = frenchDay(state?.installed.released_on);
  const checkedAt = frenchMoment(state?.last_check?.checked_at);
  const latest = state?.last_check?.latest ?? null;

  return (
    <section className="space-y-4 rounded-xl border border-line bg-surface p-6" aria-labelledby="version-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="version-title" className="text-sm font-semibold text-ink">
            Version
          </h2>
          <p className="mt-0.5 text-xs text-muted">Version installée et versions publiées sur swinux-Linux.</p>
        </div>
        <button
          type="button"
          onClick={() => void check()}
          disabled={checking || !state}
          className="inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-raised disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${checking ? 'motion-safe:animate-spin' : ''}`} aria-hidden="true" />
          {checking ? 'Vérification…' : 'Vérifier les mises à jour'}
        </button>
      </div>

      {state && (
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[max-content_1fr]">
          <dt className="text-muted">Version installée</dt>
          <dd className="font-mono text-ink">{state.installed.version}</dd>
          <dt className="text-muted">Date de sortie</dt>
          <dd className="text-ink">
            {released ?? (state.installed.source === 'sources' ? 'non publiée (version des sources en cours)' : 'inconnue')}
          </dd>
          <dt className="text-muted">Dernière vérification</dt>
          <dd className="text-ink" aria-live="polite">
            {checkedAt ? `${checkedAt}${state.last_check?.automatic ? ' (automatique)' : ''}` : 'jamais'}
          </dd>
          {latest && (
            <>
              <dt className="text-muted">Dernière version publiée</dt>
              <dd className="text-ink">
                <span className="font-mono">{latest.version}</span>
                {latest.published_at && <span className="text-muted"> · mise en ligne le {frenchDay(latest.published_at)}</span>}
              </dd>
            </>
          )}
        </dl>
      )}

      {state && (
        <NoticeBanner tone={summary.tone} title={summary.title}>
          {summary.detail}
          {latest && (
            <a href={latest.release_url} target="_blank" rel="noreferrer noopener" className="ml-1 inline-flex items-center gap-1 font-medium text-accent hover:underline">
              Voir la publication <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          )}
          {commands.length > 0 && (
            <span className="mt-2 block">
              Téléchargez le paquet depuis la publication, puis, dans le dossier où il se trouve :
              <code className="mt-1 block whitespace-pre-wrap rounded-md bg-raised px-2 py-1 font-mono text-xs text-ink">{commands.join('\n')}</code>
            </span>
          )}
        </NoticeBanner>
      )}

      {state && (
        <label className="flex items-start gap-3 text-sm text-ink">
          <input
            type="checkbox"
            className="mt-1"
            checked={state.automatic}
            disabled={saving}
            onChange={(e) => void toggle(e.target.checked)}
          />
          <span>
            Vérifier automatiquement, une fois par jour
            <span className="block text-xs text-muted">
              Désactivé par défaut. Le serveur local envoie une seule requête à api.github.com (la liste des publications de
              swinux-Linux), sans aucune donnée de vos projets ni de vous. Rien n’est téléchargé ni installé : une nouvelle version
              est seulement signalée ici. Sans réseau, la vérification échoue sans gêner le reste.
            </span>
          </span>
        </label>
      )}

      {!state && !error && <p className="text-xs text-muted">Lecture de la version…</p>}
      {error && (
        <NoticeBanner tone="unavailable" title="Erreur">
          {error}
        </NoticeBanner>
      )}
    </section>
  );
}
