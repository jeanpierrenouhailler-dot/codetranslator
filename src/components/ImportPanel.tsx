import { type FormEvent, useEffect, useState } from 'react';
import { groupBy } from '../lib/compat';
import { languageName } from '../lib/languages';
import { useEngine } from '../lib/useEngine';
import { NoticeBanner } from './StatusView';
import { ApiError, fetchDemos, importProject, importZip } from '../lib/api';
import type { DemoInfo, ImportRequest, TargetLanguage } from '../types/project';

type Origin = 'demo' | 'local' | 'zip' | 'git' | 'github';

const ORIGINS: Array<{ id: Origin; label: string }> = [
  { id: 'local', label: 'Dossier local' },
  { id: 'zip', label: 'Archive ZIP' },
  { id: 'git', label: 'Dépôt Git local' },
  { id: 'github', label: 'GitHub' },
  { id: 'demo', label: 'Démonstration' },
];
const DEFAULT_EXCLUDED = 'node_modules, __pycache__, .venv, venv, dist, build, coverage';

const INPUT =
  'w-full min-w-0 rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-indigo-600';
const LABEL = 'flex min-w-0 flex-col gap-1 text-xs font-medium text-muted';

export function ImportPanel({ onImported }: { onImported: (id: string) => void }) {
  const engine = useEngine();
  const targetGroups = engine.data ? groupBy(engine.data.matrix, 'target') : [];
  const [origin, setOrigin] = useState<Origin>('local');
  const [path, setPath] = useState('');
  const [url, setUrl] = useState('');
  const [ref, setRef] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [demos, setDemos] = useState<DemoInfo[]>([]);
  const [demo, setDemo] = useState('');
  const [target, setTarget] = useState<TargetLanguage | ''>('');
  const [excluded, setExcluded] = useState(DEFAULT_EXCLUDED);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchDemos()
      .then((res) => {
        setDemos(res.demos);
        setDemo((current) => current || (res.demos[0]?.id ?? ''));
      })
      .catch(() => setDemos([]));
  }, []);

  const ready =
    { demo: Boolean(demo), local: Boolean(path.trim()), git: Boolean(path.trim()), zip: file !== null, github: Boolean(url.trim()) && confirmed }[origin];

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    const excludedDirs = excluded.split(',').map((d) => d.trim()).filter(Boolean);
    try {
      if (origin === 'zip') {
        onImported((await importZip(file as File, target || null, excludedDirs)).id);
        return;
      }
      const request: ImportRequest = { kind: origin, target_language: target || null, options: { excluded_dirs: excludedDirs } };
      if (origin === 'demo') request.demo = demo;
      if (origin === 'local' || origin === 'git') request.path = path.trim();
      if (origin === 'github') {
        request.url = url.trim();
        request.confirm_download = confirmed;
      }
      if ((origin === 'git' || origin === 'github') && ref.trim()) request.ref = ref.trim();
      onImported((await importProject(request)).id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Import impossible : le serveur ne répond pas.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      onSubmit={(e) => void submit(e)}
      className="space-y-4 rounded-xl border border-line bg-surface p-5"
    >
      <h2 className="text-sm font-semibold text-ink">Importer un projet</h2>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Origine du projet">
        {ORIGINS.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={origin === item.id}
            data-demo-id={`origine-${item.id}`}
            onClick={() => {
              setOrigin(item.id);
              setError(null);
            }}
            className={`rounded-md border px-3 py-1.5 text-xs font-medium ${
              origin === item.id
                ? 'border-indigo-600 bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300'
                : 'border-line text-muted hover:bg-raised'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {(origin === 'local' || origin === 'git') && (
          <label className={LABEL}>
            Chemin absolu du dossier
            <input value={path} onChange={(e) => setPath(e.target.value)} placeholder="/home/vous/mon-projet" className={`${INPUT} font-mono`} />
          </label>
        )}
        {origin === 'github' && (
          <label className={LABEL}>
            URL du dépôt public
            <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/proprietaire/depot" className={`${INPUT} font-mono`} />
          </label>
        )}
        {(origin === 'git' || origin === 'github') && (
          <label className={LABEL}>
            Branche, étiquette ou commit (optionnel)
            <input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="HEAD" className={`${INPUT} font-mono`} />
          </label>
        )}
        {origin === 'zip' && (
          <label className={LABEL}>
            Archive (50 Mo maximum)
            <input type="file" accept=".zip,application/zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className={INPUT} />
          </label>
        )}
        {origin === 'demo' && (
          <label className={LABEL}>
            Projet fourni
            <select value={demo} onChange={(e) => setDemo(e.target.value)} className={INPUT}>
              {demos.map((d) => (
                <option key={d.id} value={d.id}>{d.title}</option>
              ))}
            </select>
            <span className="font-normal">{demos.find((d) => d.id === demo)?.description}</span>
          </label>
        )}
        <label className={LABEL}>
          Langage cible
          <select value={target} onChange={(e) => setTarget(e.target.value as TargetLanguage | '')} className={INPUT}>
            <option value="">Selon le langage dominant du projet</option>
            {targetGroups.map((g) => (
              <option key={g.language} value={g.language}>
                {languageName(g.language)} (depuis {g.others.map(languageName).join(', ')})
              </option>
            ))}
          </select>
        </label>
        <label className={LABEL}>
          Répertoires exclus, séparés par des virgules
          <input value={excluded} onChange={(e) => setExcluded(e.target.value)} className={`${INPUT} font-mono`} />
        </label>
      </div>

      {origin === 'github' && (
        <label className="flex items-start gap-2 text-sm text-ink">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} className="mt-1" />
          <span>J’autorise le téléchargement de ce dépôt depuis github.com (50 Mo maximum). L’import n’exécute pas son code.</span>
        </label>
      )}
      {error && <NoticeBanner tone="unavailable" title="Import refusé">{error}</NoticeBanner>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted">
          CodeTranslator travaille sur une copie. Le projet d’origine n’est jamais modifié.
        </p>
        <button type="submit" data-demo-id="bouton-importer" disabled={!ready || busy} className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50">
          {busy ? 'Import et analyse…' : 'Importer et analyser'}
        </button>
      </div>
    </form>
  );
}
