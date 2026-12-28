import { type FormEvent, useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { ErrorState, LoadingState, NoticeBanner } from '../components/StatusView';
import { AiSettings } from '../components/AiSettings';
import { VersionSettings } from '../components/VersionSettings';
import { fetchSettings, updateSettings } from '../lib/api';
import type { AppSettings, ThemeMode } from '../types/api';

interface SettingsViewProps {
  themeMode: ThemeMode;
  onThemeChange: (mode: ThemeMode) => void;
}

export function SettingsView({ themeMode, onThemeChange }: SettingsViewProps) {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSettings();
      setSettings(res.settings);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur de lecture des paramètres.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setSavedNotice(false);
    setError(null);
    try {
      const res = await updateSettings(settings);
      setSettings(res.settings);
      onThemeChange(res.settings.theme);
      setSavedNotice(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Échec de sauvegarde.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingState label="Lecture des préférences locales..." />;
  if (error && !settings) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!settings) return null;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">
          Paramètres
        </h1>
        <p className="mt-1 text-sm text-muted">
          Préférences persistées dans SQLite. Aucun secret ou clé API n’est stocké dans le code
          source.
        </p>
      </div>

      <form
        onSubmit={(e) => void handleSave(e)}
        className="space-y-6 rounded-xl border border-line bg-surface p-6"
      >
        <section className="space-y-3">
          <h2 className="text-sm font-semibold text-ink">Apparence</h2>
          <div className="flex flex-wrap gap-2">
            {(['light', 'dark', 'system'] as ThemeMode[]).map((mode) => {
              const label =
                mode === 'light' ? 'Clair' : mode === 'dark' ? 'Sombre' : 'Système';
              const active = settings.theme === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  onClick={() => {
                    setSettings({ ...settings, theme: mode });
                    onThemeChange(mode);
                  }}
                  className={`rounded-md border px-3.5 py-2 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                    active
                      ? 'border-indigo-600 bg-indigo-600 text-white'
                      : 'border-line bg-surface text-ink hover:bg-raised'
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>
          <p className="text-xs text-muted">
            Thème actif : {themeMode === 'system' ? 'Système' : themeMode === 'dark' ? 'Sombre' : 'Clair'}.
          </p>
        </section>

        <AiSettings settings={settings} onChange={setSettings} />

        {error && <NoticeBanner tone="unavailable" title="Erreur de sauvegarde">{error}</NoticeBanner>}
        {savedNotice && (
          <NoticeBanner tone="success" title="Paramètres enregistrés dans SQLite">
            Vos préférences sont sauvegardées localement et conservées après redémarrage.
          </NoticeBanner>
        )}

        <div className="flex justify-end border-t border-line pt-5">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0"
          >
            <Save className="h-4 w-4" aria-hidden="true" />
            {saving ? 'Sauvegarde...' : 'Enregistrer'}
          </button>
        </div>
      </form>

      <VersionSettings onSettings={(next) => setSettings((current) => (current ? { ...current, update_check_automatic: next.update_check_automatic } : next))} />
    </div>
  );
}
