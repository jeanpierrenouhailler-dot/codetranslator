import { AlertTriangle, CheckCircle2, CircleDashed, FileCode2, Loader2, ScanSearch, ShieldCheck, Shuffle, XCircle } from 'lucide-react';
import type { PipelineStep, StepState } from '../lib/explain';

const FLOW = [
  { label: 'Code source', detail: 'votre programme', icon: FileCode2, tone: 'text-accent bg-indigo-500/10 ring-indigo-500/30' },
  { label: 'Analyse', detail: 'lecture et contrôles', icon: ScanSearch, tone: 'text-accent bg-indigo-500/10 ring-indigo-500/30' },
  { label: 'Transformation', detail: 'IR versionnée', icon: Shuffle, tone: 'text-transform bg-violet-500/10 ring-violet-500/30' },
  { label: 'Code cible', detail: 'même idée, autre langage', icon: FileCode2, tone: 'text-transform bg-violet-500/10 ring-violet-500/30' },
  { label: 'Vérification', detail: 'compilateur de la cible', icon: ShieldCheck, tone: 'text-success bg-teal-500/10 ring-teal-500/30' },
];

/** The engine's chain, drawn once on the home page. The moving dashes show a direction, nothing else. */
export function FlowDiagram() {
  return (
    <figure aria-label="Le chemin d’une traduction : code source, analyse, transformation, code cible, vérification">
      <ol className="grid gap-2 sm:grid-cols-5 sm:gap-0">
        {FLOW.map((step, i) => {
          const Icon = step.icon;
          return (
            <li key={step.label} className="relative flex items-center gap-3 sm:flex-col sm:gap-2 sm:text-center">
              {i > 0 && (
                <svg className="absolute -left-1/2 top-6 hidden h-2 w-full sm:block" aria-hidden="true" preserveAspectRatio="none" viewBox="0 0 100 4">
                  <line x1="30" x2="70" y1="2" y2="2" className="ct-flow stroke-line" strokeWidth="2" style={{ animationDelay: `${i * 0.2}s` }} />
                </svg>
              )}
              <span className={`relative z-10 grid h-12 w-12 shrink-0 place-items-center rounded-2xl ring-1 ${step.tone}`}>
                <Icon className="h-5 w-5" aria-hidden="true" />
              </span>
              <span>
                <span className="block text-sm font-semibold text-ink">{step.label}</span>
                <span className="block text-xs text-muted">{step.detail}</span>
              </span>
            </li>
          );
        })}
      </ol>
    </figure>
  );
}

const STATE: Record<StepState, { icon: typeof CheckCircle2; label: string; className: string }> = {
  done: { icon: CheckCircle2, label: 'réussie', className: 'text-success border-teal-500/40 bg-teal-500/10' },
  warning: { icon: AlertTriangle, label: 'avec réserve', className: 'text-warn border-amber-500/40 bg-amber-500/10' },
  failed: { icon: XCircle, label: 'arrêtée', className: 'text-danger border-red-500/40 bg-red-500/10' },
  skipped: { icon: CircleDashed, label: 'non atteinte', className: 'text-muted border-line bg-raised' },
  pending: { icon: CircleDashed, label: 'en attente', className: 'text-muted border-line bg-surface' },
};

/**
 * The real steps of one request, as the engine's answer shows them. While the request runs, the
 * engine gives no intermediate state: the chain only says that it is working, with no percentage.
 */
export function PipelineSteps({ steps, running }: { steps: PipelineStep[]; running: boolean }) {
  return (
    <div className="space-y-2">
      {running && (
        <p role="status" className="flex items-center gap-2 text-xs font-medium text-accent">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          Le moteur travaille : il renverra le résultat de chaque étape à la fin.
        </p>
      )}
      <ol data-demo-id={running ? undefined : 'etapes-traduction'} className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5" aria-label="Étapes de la traduction">
        {steps.map((step, i) => {
          const state = STATE[running ? 'pending' : step.state];
          const Icon = state.icon;
          return (
            <li key={step.id} className={`flex items-start gap-2 rounded-xl border px-3 py-2 ${running ? `${state.className} ct-pulse` : state.className}`}>
              <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-xs font-semibold text-ink">
                  <span className="text-muted">{i + 1}.</span> {step.label}
                  <span className="sr-only"> : {state.label}</span>
                </p>
                <p className="text-[11px] leading-snug text-muted">{running ? 'En attente de la réponse.' : step.detail}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
