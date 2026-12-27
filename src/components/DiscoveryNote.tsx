import { useEffect, useState } from 'react';
import { Sparkles, X } from 'lucide-react';
import { MILESTONES, loadProgress, markNoticed, nextMilestone, onProgressChange, unnoticed } from '../lib/progress';
import type { Navigate } from '../types/api';

/**
 * A quiet note when a step of the discovery path has just been done, with what could come next.
 * Nothing is scored; the note disappears when closed, and never shows while the path is hidden.
 */
export function DiscoveryNote({ onNavigate }: { onNavigate: Navigate }) {
  const [progress, setProgress] = useState(loadProgress);
  useEffect(() => onProgressChange(() => setProgress(loadProgress())), []);
  const fresh = unnoticed(progress);
  if (!fresh.length) return null;
  const milestone = MILESTONES.find((m) => m.id === fresh[0]);
  if (!milestone) return null;
  const next = nextMilestone(progress);
  const close = () => fresh.forEach(markNoticed);
  return (
    <div role="status" className="ct-rise fixed bottom-4 left-4 z-40 max-w-xs rounded-2xl border border-teal-500/40 bg-surface p-3 text-xs shadow-lg">
      <div className="flex items-start gap-2">
        <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
        <div className="min-w-0 flex-1 space-y-1">
          <p className="font-semibold text-ink">Nouvelle découverte : {milestone.title}</p>
          {next && <p className="text-muted">Ensuite, si vous voulez : {next.hint}</p>}
          <button
            type="button"
            onClick={() => {
              close();
              onNavigate('learn');
            }}
            className="font-medium text-accent hover:underline"
          >
            Voir le parcours
          </button>
        </div>
        <button type="button" onClick={close} aria-label="Fermer la note de découverte" className="rounded-md p-0.5 text-muted hover:bg-raised hover:text-ink">
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
