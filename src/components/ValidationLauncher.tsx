import { useState } from 'react';
import { PRIMARY, SECONDARY } from './ui';
import type { CallCase } from '../types/validation';

/** Explicit confirmation before any imported code runs, with optional inputs. */
export function ValidationLauncher({
  available,
  running,
  step,
  example,
  onStart,
  onCancel,
}: {
  available: boolean;
  running: boolean;
  step: string | null;
  example: string;
  onStart: (cases: CallCase[]) => void;
  onCancel: () => void;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const [text, setText] = useState('');
  const [error, setError] = useState<string | null>(null);

  const start = () => {
    setError(null);
    try {
      const cases: unknown = text.trim() ? JSON.parse(text) : [];
      if (!Array.isArray(cases)) throw new Error('liste attendue');
      onStart(cases as CallCase[]);
    } catch {
      setError('Les appels doivent former une liste JSON, comme dans l’exemple.');
    }
  };

  if (running) {
    return (
      <div role="status" className="flex flex-wrap items-center gap-4 text-sm text-ink">
        <button type="button" onClick={onCancel} className={SECONDARY}>Arrêter la validation</button>
        <span>{step ?? 'Démarrage…'}</span>
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <label data-demo-id="consentement-sandbox" className="flex items-start gap-2 text-sm text-ink">
        <input type="checkbox" className="mt-1" checked={confirmed} disabled={!available} onChange={(e) => setConfirmed(e.target.checked)} />
        <span>J’autorise l’exécution du code source et du code traduit dans la sandbox, sans réseau ni accès à mes fichiers.</span>
      </label>
      <details className="text-sm text-ink">
        <summary className="cursor-pointer">Ajouter mes propres appels de fonctions</summary>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={example}
          rows={4}
          aria-label="Appels de fonctions en JSON"
          className="mt-2 w-full rounded-xl border border-line bg-surface px-3 py-2 font-mono text-xs text-ink"
        />
      </details>
      {error && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{error}</p>}
      <button type="button" data-demo-id="bouton-valider-sandbox" disabled={!available || !confirmed} onClick={start} className={PRIMARY}>Valider dans la sandbox</button>
    </div>
  );
}
