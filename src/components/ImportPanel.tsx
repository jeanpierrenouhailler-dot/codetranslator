import { type FormEvent, useEffect, useState } from 'react';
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
  'rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600';
const LABEL = 'flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400';

export function ImportPanel({ onImported }: { onImported: (id: string) => void }) {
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
      className="space-y-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5"
    >
      <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Importer un projet</h2>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Origine du projet">
        {ORIGINS.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={origin === item.id}
            onClick={() => {
              setOrigin(item.id);
              setError(null);
            }}
            className={`rounded-md border px-3 py-1.5 text-xs font-medium ${
              origin === item.id
                ? 'border-blue-600 bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300'
                : 'border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800'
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
            <option value="typescript">TypeScript (depuis Python ou JavaScript)</option>
            <option value="javascript">JavaScript (depuis Python)</option>
            <option value="java">Java (depuis Python ou C#)</option>
            <option value="cpp">C++ (depuis Python)</option>
            <option value="rust">Rust (depuis C, C++ ou Python)</option>
            <option value="python">Python (depuis TypeScript, Ruby, Perl, PHP, R, MATLAB, Java ou C#)</option>
            <option value="kotlin">Kotlin (depuis Java)</option>
          </select>
        </label>
        <label className={LABEL}>
          Répertoires exclus, séparés par des virgules
          <input value={excluded} onChange={(e) => setExcluded(e.target.value)} className={`${INPUT} font-mono`} />
        </label>
      </div>

      {origin === 'github' && (
        <label className="flex items-start gap-2 text-sm text-slate-700 dark:text-slate-300">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} className="mt-1" />
          <span>J’autorise le téléchargement de ce dépôt depuis github.com (50 Mo maximum). L’import n’exécute pas son code.</span>
        </label>
      )}
      {error && <NoticeBanner tone="unavailable" title="Import refusé">{error}</NoticeBanner>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500 dark:text-slate-400">
          CodeTranslator travaille sur une copie. Le projet d’origine n’est jamais modifié.
        </p>
        <button type="submit" disabled={!ready || busy} className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50">
          {busy ? 'Import et analyse…' : 'Importer et analyser'}
        </button>
      </div>
    </form>
  );
}
