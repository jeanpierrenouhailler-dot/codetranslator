import { AlertTriangle, Info, Lightbulb, XCircle } from 'lucide-react';
import type { DiagnosticItem } from '../types/api';
import { SEVERITY_LABEL, explainDiagnostics } from '../lib/explain';
import { understandDiagnostic } from '../lib/understand';
import { UnderstandButton } from './Understand';

const TONE: Record<DiagnosticItem['severity'], { icon: typeof Info; className: string }> = {
  fatal: { icon: XCircle, className: 'border-red-500/30 bg-red-500/5 text-danger' },
  error: { icon: XCircle, className: 'border-red-500/30 bg-red-500/5 text-danger' },
  warning: { icon: AlertTriangle, className: 'border-amber-500/30 bg-amber-500/5 text-warn' },
  info: { icon: Info, className: 'border-indigo-500/20 bg-indigo-500/5 text-accent' },
};

/**
 * The engine's diagnostics, grouped by what they mean, in plain words. Each group keeps the
 * engine's own messages and positions: the explanation never adds a fact the engine did not give.
 */
export function Explanations({
  diagnostics,
  blocked,
  languages,
}: {
  diagnostics: DiagnosticItem[];
  blocked: boolean;
  /** When given, each message gets a « Comprendre » button (Phase UI 2). */
  languages?: { source: string; target?: string };
}) {
  const groups = explainDiagnostics(diagnostics);
  if (groups.length === 0) {
    return (
      <p className="flex items-start gap-2 text-sm text-muted">
        <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
        Le moteur n’a rien signalé : toutes les constructions du fichier sont dans le sous-ensemble de ce sens.
      </p>
    );
  }
  return (
    <div className="space-y-3">
      {blocked && (
        <p className="flex items-start gap-2 text-sm text-ink">
          <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-transform" aria-hidden="true" />
          Le moteur a préféré ne rien produire plutôt qu’un code approximatif. Voici pourquoi, avec ses propres messages.
        </p>
      )}
      <ul className="space-y-2">
        {groups.map((g) => {
          const tone = TONE[g.severity];
          const Icon = tone.icon;
          return (
            <li key={`${g.kind}-${g.severity}`} className={`rounded-xl border p-3 ${tone.className}`}>
              <div className="flex flex-wrap items-center gap-2">
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <p className="text-sm font-semibold text-ink">{g.title}</p>
                <span className="text-[11px] font-semibold uppercase tracking-wide">
                  {SEVERITY_LABEL[g.severity]} · {g.items.length}
                </span>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-muted">{g.meaning}</p>
              <ul className="mt-2 space-y-1.5">
                {g.items.map((d, i) => (
                  <li key={`${d.code}-${i}`} className="rounded-lg bg-surface/80 px-2.5 py-1.5 text-xs text-ink">
                    <span className="font-medium">
                      {d.location ? `Ligne ${d.location.start.line}, colonne ${d.location.start.column} : ` : ''}
                    </span>
                    {d.message}
                    {d.hint && <span className="mt-0.5 block text-muted">Piste du moteur : {d.hint}</span>}
                    <span className="mt-0.5 flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[10px] text-muted">{d.code}</span>
                      {languages && <UnderstandButton build={() => understandDiagnostic(d, languages.source, languages.target)} />}
                    </span>
                  </li>
                ))}
              </ul>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
