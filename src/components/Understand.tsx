import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { HelpCircle, X } from 'lucide-react';
import {
  aiAvailability,
  CATEGORY_LABEL,
  CERTAINTY_LABEL,
  PROVENANCE_HELP,
  PROVENANCE_LABEL,
  type Provenance,
  type Understanding,
} from '../lib/understand';
import { markMilestone } from '../lib/progress';
import { useEngine } from '../lib/useEngine';
import { Badge } from './ui';

interface UnderstandApi {
  open: (understanding: Understanding) => void;
}

const UnderstandContext = createContext<UnderstandApi>({ open: () => undefined });

export const useUnderstand = () => useContext(UnderstandContext);

const PROVENANCE_TONE: Record<Provenance, string> = {
  engine: 'border-indigo-400/50 bg-indigo-500/10 text-accent',
  verified: 'border-teal-500/40 bg-teal-500/10 text-success',
  pedagogy: 'border-line bg-raised text-muted',
  documentation: 'border-violet-400/50 bg-violet-500/10 text-transform',
  ai: 'border-amber-400/50 bg-amber-500/10 text-warn',
};

export function ProvenanceChip({ provenance }: { provenance: Provenance }) {
  return (
    <span
      title={PROVENANCE_HELP[provenance]}
      className={`inline-flex shrink-0 items-center rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${PROVENANCE_TONE[provenance]}`}
    >
      {PROVENANCE_LABEL[provenance]}
    </span>
  );
}

export function UnderstandingBody({ understanding }: { understanding: Understanding }) {
  return (
    <div className="space-y-4">
      {understanding.limit && (
        <p className="rounded-xl border border-amber-400/40 bg-amber-500/10 p-3 text-xs leading-relaxed text-warn">{understanding.limit}</p>
      )}
      {understanding.sections.map((section) => (
        <section key={section.heading} className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">{section.heading}</h3>
          <ul className="space-y-2">
            {section.items.map((item, index) => (
              <li key={index} className="space-y-1.5 text-sm leading-relaxed text-ink">
                <div className="flex flex-wrap items-start gap-2">
                  <ProvenanceChip provenance={item.provenance} />
                  <span className="min-w-0 flex-1 break-words">{item.text}</span>
                </div>
                {item.code && (
                  <div className="grid gap-1.5">
                    {item.code.before !== undefined && (
                      <pre className="overflow-x-auto rounded-lg border border-line bg-raised px-2.5 py-1.5 font-mono text-[11px] text-ink">
                        <span className="sr-only">Source : </span>
                        {item.code.before}
                      </pre>
                    )}
                    {item.code.after !== undefined && (
                      <pre className="overflow-x-auto rounded-lg border border-violet-400/40 bg-violet-500/5 px-2.5 py-1.5 font-mono text-[11px] text-ink">
                        <span className="sr-only">Cible : </span>
                        {item.code.after}
                      </pre>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Panel({ understanding, onClose }: { understanding: Understanding; onClose: () => void }) {
  const engine = useEngine();
  const ref = useRef<HTMLDivElement>(null);
  const ai = aiAvailability(engine.data?.health ?? null);

  useEffect(() => {
    ref.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [understanding, onClose]);

  return (
    <div
      ref={ref}
      tabIndex={-1}
      role="dialog"
      aria-modal="false"
      aria-labelledby="understand-title"
      className="ct-rise fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l border-line bg-surface shadow-2xl outline-none sm:w-[440px]"
    >
      <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0 space-y-1">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-transform">Comprendre cette partie</p>
          <h2 id="understand-title" className="break-words text-base font-semibold text-ink">
            {understanding.title}
          </h2>
          <div className="flex flex-wrap gap-1.5">
            <Badge tone="transform">{CATEGORY_LABEL[understanding.category]}</Badge>
            <Badge tone={understanding.certainty === 'established' ? 'success' : understanding.certainty === 'none' ? 'warn' : 'muted'}>
              {CERTAINTY_LABEL[understanding.certainty]}
            </Badge>
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Fermer le panneau" className="rounded-lg p-1.5 text-muted hover:bg-raised hover:text-ink">
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto px-4 py-4">
        <UnderstandingBody understanding={understanding} />
        <section className="space-y-2 border-t border-line pt-4">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">Assistance IA (facultative)</h3>
          <div className="flex flex-wrap items-start gap-2 text-sm text-ink">
            <ProvenanceChip provenance={ai.provenance} />
            <span className="min-w-0 flex-1">{ai.text}</span>
          </div>
        </section>
        <details className="text-xs text-muted">
          <summary className="cursor-pointer font-medium hover:text-ink">D’où viennent ces phrases ?</summary>
          <dl className="mt-2 space-y-1.5">
            {(Object.keys(PROVENANCE_LABEL) as Provenance[]).map((p) => (
              <div key={p} className="flex flex-wrap items-start gap-2">
                <dt>
                  <ProvenanceChip provenance={p} />
                </dt>
                <dd className="min-w-0 flex-1">{PROVENANCE_HELP[p]}</dd>
              </div>
            ))}
          </dl>
        </details>
      </div>
    </div>
  );
}

export function UnderstandProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState<Understanding | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  const open = useCallback((understanding: Understanding) => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setCurrent(understanding);
    if (understanding.category === 'diagnostic' || understanding.category === 'blocking') markMilestone('diagnostic_understood');
  }, []);

  const close = useCallback(() => {
    setCurrent(null);
    opener.current?.focus();
  }, []);

  const api = useMemo(() => ({ open }), [open]);
  return (
    <UnderstandContext.Provider value={api}>
      {children}
      {current && <Panel understanding={current} onClose={close} />}
    </UnderstandContext.Provider>
  );
}

/** Small button that opens the panel with an explanation built on click (never before). */
export function UnderstandButton({ build, label = 'Comprendre', className = '' }: { build: () => Understanding; label?: string; className?: string }) {
  const { open } = useUnderstand();
  return (
    <button
      type="button"
      onClick={() => open(build())}
      className={`inline-flex items-center gap-1 rounded-lg border border-line px-2 py-0.5 text-[11px] font-medium text-transform hover:border-violet-400 hover:bg-violet-500/10 ${className}`}
    >
      <HelpCircle className="h-3 w-3" aria-hidden="true" />
      {label}
    </button>
  );
}
