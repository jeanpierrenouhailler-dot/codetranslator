import type { ReactNode } from 'react';
import { RefreshCw } from 'lucide-react';
import { languageColor, languageName } from '../lib/languages';

export const CARD = 'ct-card';
export const PRIMARY =
  'inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors';
export const SECONDARY =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-line bg-surface px-4 py-2 text-sm font-medium text-ink hover:bg-raised disabled:opacity-50 disabled:cursor-not-allowed transition-colors';
export const TONE = {
  ok: 'text-success',
  warn: 'text-warn',
  bad: 'text-danger',
  muted: 'text-muted',
};

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold text-ink">{title}</h2>
      {children}
    </section>
  );
}

export function DataTable({ head, rows, empty }: { head: string[]; rows: ReactNode[][]; empty: string }) {
  if (rows.length === 0) return <p className="text-sm text-muted">{empty}</p>;
  return (
    <div className={`relative overflow-x-auto ${CARD}`}>
      <table className="w-full text-left text-sm text-ink">
        <thead>
          <tr className="border-b border-line text-xs font-medium text-muted">
            {head.map((h) => <th key={h} className="px-4 py-2">{h}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((row, i) => (
            <tr key={i}>{row.map((cell, j) => <td key={j} className="px-4 py-2 align-top">{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The message of a diagnostic row (badge, message, buttons, in a wrapping flex row). Its 12rem basis makes it go to its
 * own line when the row is narrow; with flex-1 alone (basis 0) it stayed on the line and shrank to a few letters.
 */
export const ROW_MESSAGE = 'min-w-0 flex-[1_1_12rem] break-words text-ink';
export const Mono = ({ children }: { children: ReactNode }) => <span className="break-words font-mono text-xs">{children}</span>;

/** Title of a screen, its one-line purpose and its actions. */
export function PageHeader({
  title,
  description,
  eyebrow,
  actions,
}: {
  title: string;
  description?: ReactNode;
  eyebrow?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0 max-w-3xl">
        {eyebrow && <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-transform">{eyebrow}</p>}
        <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl [text-wrap:balance]">{title}</h1>
        {description && <p className="mt-1.5 text-sm leading-relaxed text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function RefreshButton({ onClick, label = 'Actualiser' }: { onClick: () => void; label?: string }) {
  return (
    <button type="button" onClick={onClick} className={`${SECONDARY} px-3 py-2 text-xs`}>
      <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
      {label}
    </button>
  );
}

/** The colour mark of a language. Always next to its name: colour is never the only cue. */
export function LanguageDot({ id, size = 10 }: { id: string; size?: number }) {
  return (
    <span
      aria-hidden="true"
      className="inline-block shrink-0 rounded-full"
      style={{ width: size, height: size, background: languageColor(id) }}
    />
  );
}

export function LanguageChip({ id, label, muted = false }: { id: string; label?: string; muted?: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-0.5 text-xs font-medium ${
        muted ? 'text-muted' : 'text-ink'
      } bg-surface`}
    >
      <LanguageDot id={id} size={8} />
      {label ?? languageName(id)}
    </span>
  );
}

export function Direction({ source, target }: { source: string; target: string }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <LanguageChip id={source} />
      <span aria-label="vers" className="text-muted">→</span>
      <LanguageChip id={target} />
    </span>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon,
  tone = 'accent',
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  tone?: 'accent' | 'transform' | 'success' | 'warn' | 'danger' | 'muted';
}) {
  const color = {
    accent: 'text-accent bg-indigo-500/10',
    transform: 'text-transform bg-violet-500/10',
    success: 'text-success bg-teal-500/10',
    warn: 'text-warn bg-amber-500/10',
    danger: 'text-danger bg-red-500/10',
    muted: 'text-muted bg-raised',
  }[tone];
  return (
    <div className={`${CARD} flex items-start gap-3 p-4`}>
      {icon && <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl ${color}`} aria-hidden="true">{icon}</span>}
      <div className="min-w-0">
        <p className="text-xs font-medium text-muted">{label}</p>
        <p className="mt-0.5 break-words text-2xl font-semibold tabular-nums text-ink">{value}</p>
        {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
      </div>
    </div>
  );
}

/** A state shown as text and icon, with a colour that only repeats it. */
export function Badge({ tone, children }: { tone: keyof typeof BADGE; children: ReactNode }) {
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${BADGE[tone]}`}>{children}</span>;
}

const BADGE = {
  accent: 'bg-indigo-500/10 text-accent',
  transform: 'bg-violet-500/10 text-transform',
  success: 'bg-teal-500/10 text-success',
  warn: 'bg-amber-500/15 text-warn',
  danger: 'bg-red-500/10 text-danger',
  muted: 'bg-raised text-muted',
};

/**
 * Frame of every chart: title, description, legend, loading / error / empty states, and a text
 * alternative (a table or a list) that screen readers and curious people can open.
 */
export function ChartFrame({
  title,
  description,
  legend,
  state = 'ready',
  error,
  empty,
  alternative,
  actions,
  children,
}: {
  title: string;
  description?: ReactNode;
  legend?: ReactNode;
  state?: 'loading' | 'error' | 'empty' | 'ready';
  error?: string;
  empty?: ReactNode;
  alternative?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <section className={`${CARD} flex min-w-0 flex-col gap-3 p-4 sm:p-5`} aria-label={title}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          {description && <p className="mt-0.5 text-xs leading-relaxed text-muted">{description}</p>}
        </div>
        {actions}
      </div>
      {state === 'loading' && (
        <div role="status" className="ct-pulse h-40 rounded-xl bg-raised" aria-label={`Chargement : ${title}`} />
      )}
      {state === 'error' && (
        <p role="alert" className="rounded-xl border border-red-500/30 bg-red-500/5 p-3 text-sm text-danger">
          {error ?? 'Données indisponibles.'}
        </p>
      )}
      {state === 'empty' && <div className="rounded-xl border border-dashed border-line p-4 text-sm text-muted">{empty}</div>}
      {state === 'ready' && (
        <>
          <div className="min-w-0">{children}</div>
          {legend && <div className="text-xs text-muted">{legend}</div>}
          {alternative && (
            <details className="text-xs text-muted">
              <summary className="cursor-pointer select-none font-medium hover:text-ink">Voir les données en texte</summary>
              <div className="relative mt-2 overflow-x-auto">{alternative}</div>
            </details>
          )}
        </>
      )}
    </section>
  );
}
