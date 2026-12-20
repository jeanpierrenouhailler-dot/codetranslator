import { useEffect, useState } from 'react';
import { NoticeBanner } from './StatusView';
import { SECONDARY } from './ui';
import { fetchAiStatus } from '../lib/api';
import type { AiStatus } from '../types/ai';
import type { AppSettings } from '../types/api';

const FIELD = 'rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 disabled:opacity-50';
const LABEL = 'flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400 max-w-md';

function Choice({ checked, onChange, title, children }: { checked: boolean; onChange: (value: boolean) => void; title: string; children: string }) {
  return (
    <label className="flex items-start gap-3 text-sm text-slate-700 dark:text-slate-300">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-1 h-4 w-4 rounded border-slate-300 accent-blue-600" />
      <span>
        <span className="font-medium block">{title}</span>
        <span className="text-xs text-slate-500 dark:text-slate-400">{children}</span>
      </span>
    </label>
  );
}

export function AiSettings({ settings, onChange }: { settings: AppSettings; onChange: (next: AppSettings) => void }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checks, setChecks] = useState(0);
  const { ai_enabled, ai_provider, ai_model, ai_endpoint, allow_remote_ai } = settings;
  const set = (partial: Partial<AppSettings>) => onChange({ ...settings, ...partial });

  useEffect(() => {
    let current = true;
    // Wait until typing stops. With the assistance off, nothing is contacted.
    const timer = window.setTimeout(() => {
      fetchAiStatus({ ai_enabled, ai_provider, ai_model, ai_endpoint, allow_remote_ai })
        .then((result) => current && (setStatus(result), setError(null)))
        .catch((err) => current && (setStatus(null), setError(err instanceof Error ? err.message : 'État illisible.')));
    }, 400);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [ai_enabled, ai_provider, ai_model, ai_endpoint, allow_remote_ai, checks]);

  const models = status?.providers.find((p) => p.provider_id === ai_provider)?.models ?? [];
  return (
    <section className="space-y-4 border-t border-slate-200 dark:border-slate-800 pt-5">
      <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Assistance IA (facultative)</h2>
      <Choice checked={ai_enabled} onChange={(value) => set({ ai_enabled: value, ai_provider: value && ai_provider === 'disabled' ? 'ollama' : ai_provider })} title="Activer l’assistance IA">
        Désactivée par défaut. Le moteur de traduction n’en dépend jamais. Désactivée, aucun service n’est contacté, même local.
      </Choice>

      {ai_enabled && (
        <>
          <label className={LABEL}>
            Fournisseur
            <select value={ai_provider} onChange={(e) => set({ ai_provider: e.target.value as AppSettings['ai_provider'], ai_model: '', ai_endpoint: '' })} className={FIELD}>
              <option value="ollama">Ollama, sur cet ordinateur (recommandé)</option>
              <option value="compatible">Service compatible avec l’API « chat completions » (expérimental)</option>
              <option value="disabled">Aucun</option>
            </select>
          </label>
          {ai_provider !== 'disabled' && (
            <>
              <label className={LABEL}>
                Adresse du service
                <input value={ai_endpoint} onChange={(e) => set({ ai_endpoint: e.target.value })} placeholder={ai_provider === 'ollama' ? 'http://127.0.0.1:11434' : 'https://exemple.org/v1'} className={`${FIELD} font-mono`} />
              </label>
              <label className={LABEL}>
                Modèle
                {models.length > 0 ? (
                  <select value={ai_model} onChange={(e) => set({ ai_model: e.target.value })} className={FIELD}>
                    <option value="">Choisir…</option>
                    {models.map((m) => (
                      <option key={m.name} value={m.name}>{m.name}{m.parameters ? `, ${m.parameters}` : ''}{m.remote ? ` : DISTANT, sur ${m.remote_host ?? 'un autre service'}` : ' : local'}</option>
                    ))}
                  </select>
                ) : (
                  <input value={ai_model} onChange={(e) => set({ ai_model: e.target.value })} className={`${FIELD} font-mono`} />
                )}
              </label>
              {ai_provider === 'compatible' && (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Clé d’accès : variable d’environnement <code className="font-mono">CODETRANSLATOR_AI_API_KEY</code>, {status?.key_present ? 'présente' : 'absente'}. Elle n’est jamais enregistrée ici. Un service distant peut être payant : voyez ses tarifs.
                </p>
              )}
              <label className={LABEL}>
                Délai maximal d’une réponse, en secondes
                <input type="number" min={10} max={3600} value={settings.ai_timeout_seconds} onChange={(e) => set({ ai_timeout_seconds: Number(e.target.value) })} className={FIELD} />
              </label>
            </>
          )}
          <Choice checked={allow_remote_ai} onChange={(value) => set({ allow_remote_ai: value })} title="Autoriser les fournisseurs distants">
            Même autorisé, chaque envoi montre son contenu exact et demande votre confirmation.
          </Choice>
          <Choice checked={settings.ai_history} onChange={(value) => set({ ai_history: value })} title="Conserver l’historique des demandes">
            Sans historique, seuls restent le code accepté, son origine et un journal sans code.
          </Choice>
          {error && <NoticeBanner tone="unavailable" title="Réglage invalide">{error}</NoticeBanner>}
          {status && (
            <NoticeBanner
              tone={!status.ready ? 'unavailable' : status.destination?.remote ? 'unavailable' : 'success'}
              title={!status.ready ? 'Non disponible' : status.destination?.remote ? `Distant : les demandes iront à ${status.destination.host}` : 'Disponible sur cet ordinateur'}
            >
              {status.reason}
            </NoticeBanner>
          )}
          <button type="button" onClick={() => setChecks(checks + 1)} className={SECONDARY}>Vérifier à nouveau</button>
        </>
      )}
    </section>
  );
}
