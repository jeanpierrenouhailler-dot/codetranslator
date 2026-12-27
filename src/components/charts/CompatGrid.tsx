import { useMemo, useState } from 'react';
import { Check, Minus, Play } from 'lucide-react';
import type { CompatibilityEntry, ConstructStatus } from '../../types/api';
import { CONSTRUCT_LABEL, availableDirections, directionLabel, pairTotals } from '../../lib/compat';
import { languageName } from '../../lib/languages';
import { Badge, ChartFrame, LanguageDot, PRIMARY } from '../ui';
import { UnderstandButton } from '../Understand';
import { understandDirection } from '../../lib/understand';

const SEGMENTS = [
  { key: 'same', label: 'Identiques', className: 'bg-teal-500' },
  { key: 'warned', label: 'Avertis', className: 'bg-amber-400' },
  { key: 'blocked', label: 'Bloqués (refus expliqué)', className: 'bg-slate-400 dark:bg-slate-500' },
] as const;

const CONSTRUCT_TONE: Record<ConstructStatus, 'success' | 'warn' | 'muted' | 'danger'> = {
  SUPPORTED: 'success',
  PARTIAL: 'warn',
  UNSUPPORTED: 'muted',
  NOT_VERIFIED: 'danger',
};

/** Proportions of a direction's cases, as a bar with its numbers next to it. */
export function CaseBar({ same, warned, blocked, cases, thin = false }: { same: number; warned: number; blocked: number; cases: number; thin?: boolean }) {
  const values = { same, warned, blocked };
  return (
    <div className={`flex w-full overflow-hidden rounded-full bg-raised ${thin ? 'h-1.5' : 'h-2.5'}`} aria-hidden="true">
      {SEGMENTS.map((s) => (
        <span key={s.key} className={s.className} style={{ width: `${cases ? (values[s.key] / cases) * 100 : 0}%` }} />
      ))}
    </div>
  );
}

/**
 * The compatibility matrix as a grid: sources in rows, targets in columns. A cell exists only where
 * the engine declares a direction; its numbers are those of the conformance suite.
 */
export function CompatGrid({
  matrix,
  state = 'ready',
  error,
  onTry,
}: {
  matrix: CompatibilityEntry[];
  state?: 'loading' | 'error' | 'ready';
  error?: string;
  onTry?: (source: string, target: string) => void;
}) {
  const directions = useMemo(() => availableDirections(matrix), [matrix]);
  const sources = useMemo(() => [...new Set(directions.map((d) => d.source))], [directions]);
  const targets = useMemo(() => [...new Set(directions.map((d) => d.target))], [directions]);
  const [picked, setPicked] = useState<string | null>(null);
  const entry = directions.find((d) => `${d.source}->${d.target}` === picked)?.entry ?? null;
  const totals = entry ? pairTotals(entry) : null;

  return (
    <ChartFrame
      title="Matrice de compatibilité"
      description="Sources en lignes, cibles en colonnes. Chaque case vient de la suite de conformité : cas du catalogue traduits, exécutés et comparés en sandbox. Cliquez sur une case pour le détail."
      state={state === 'ready' && directions.length === 0 ? 'empty' : state}
      error={error}
      empty="Aucun sens déclaré par le moteur."
      legend={
        <ul className="flex flex-wrap gap-x-4 gap-y-1">
          {SEGMENTS.map((s) => (
            <li key={s.key} className="inline-flex items-center gap-1.5">
              <span className={`h-2.5 w-2.5 rounded-sm ${s.className}`} aria-hidden="true" />
              {s.label}
            </li>
          ))}
          <li className="inline-flex items-center gap-1.5">
            <Minus className="h-3 w-3" aria-hidden="true" /> Pas de sens dans le moteur
          </li>
        </ul>
      }
      alternative={
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-line">
              {['Sens', 'Cas', 'Identiques', 'Avertis', 'Bloqués', 'Conformes à l’attendu'].map((h) => (
                <th key={h} className="py-1 pr-3 font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {directions.map((d) => {
              const t = pairTotals(d.entry);
              return (
                <tr key={`${d.source}-${d.target}`} className="border-b border-line/60">
                  <td className="py-1 pr-3">{directionLabel(d.source, d.target)}</td>
                  {t ? (
                    <>
                      <td className="py-1 pr-3 tabular-nums">{t.cases}</td>
                      <td className="py-1 pr-3 tabular-nums">{t.same}</td>
                      <td className="py-1 pr-3 tabular-nums">{t.warned}</td>
                      <td className="py-1 pr-3 tabular-nums">{t.blocked}</td>
                      <td className="py-1 pr-3 tabular-nums">{t.passed}/{t.cases}</td>
                    </>
                  ) : (
                    <td colSpan={5} className="py-1">Non vérifié</td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      }
    >
      <div className="relative overflow-x-auto">
        <table className="w-full border-separate border-spacing-1 text-xs">
          <caption className="sr-only">Sens de traduction : source en ligne, cible en colonne</caption>
          <thead>
            <tr>
              <th scope="col" className="sticky left-0 z-10 w-28 bg-surface px-1 text-left font-medium text-muted">
                <span className="sr-only">Source</span>
                <span aria-hidden="true">source ↓ / cible →</span>
              </th>
              {targets.map((t) => (
                <th key={t} scope="col" className="px-1 pb-1 font-semibold text-ink">
                  <span className="inline-flex items-center gap-1 whitespace-nowrap">
                    <LanguageDot id={t} size={8} />
                    {languageName(t)}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s}>
                <th scope="row" className="sticky left-0 z-10 whitespace-nowrap bg-surface pr-2 text-left font-semibold text-ink">
                  <span className="inline-flex items-center gap-1.5">
                    <LanguageDot id={s} size={8} />
                    {languageName(s)}
                  </span>
                </th>
                {targets.map((t) => {
                  const d = directions.find((x) => x.source === s && x.target === t);
                  if (!d) {
                    return (
                      <td key={t} className="h-12 min-w-14 rounded-lg bg-raised/50 text-center text-muted/60">
                        <Minus className="mx-auto h-3 w-3" aria-hidden="true" />
                        <span className="sr-only">{directionLabel(s, t)} : pas de sens</span>
                      </td>
                    );
                  }
                  const total = pairTotals(d.entry);
                  const key = `${s}->${t}`;
                  const active = picked === key;
                  return (
                    <td key={t} className="h-12 min-w-14 p-0">
                      <button
                        type="button"
                        onClick={() => setPicked(active ? null : key)}
                        aria-pressed={active}
                        aria-label={`${directionLabel(s, t)} : ${
                          total ? `${total.cases} cas, ${total.same} identiques, ${total.warned} avertis, ${total.blocked} bloqués` : 'non vérifié'
                        }`}
                        className={`flex h-full w-full flex-col justify-center gap-1 rounded-lg border px-1.5 py-1 text-left transition-colors ${
                          active ? 'border-indigo-500 bg-indigo-500/10' : 'border-teal-500/30 bg-teal-500/10 hover:border-indigo-400'
                        }`}
                      >
                        <span className="flex items-center gap-1 font-semibold tabular-nums text-ink">
                          <Check className="h-3 w-3 text-success" aria-hidden="true" />
                          {total ? total.cases : '?'}
                        </span>
                        {total && <CaseBar {...total} thin />}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {entry && (
        <div className="ct-rise mt-3 space-y-3 rounded-xl border border-line bg-raised/60 p-4" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-ink">{directionLabel(entry.source, entry.target)}</h3>
              <Badge tone="warn">{entry.status === 'experimental' ? 'Expérimental' : entry.status}</Badge>
              {totals && !totals.current && <Badge tone="danger">Résultats périmés</Badge>}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <UnderstandButton build={() => understandDirection(entry)} label="Comprendre ce sens" />
              {onTry && (
                <button type="button" onClick={() => onTry(entry.source, entry.target)} className={`${PRIMARY} px-3 py-1.5 text-xs`}>
                  <Play className="h-3.5 w-3.5" aria-hidden="true" /> Essayer ce sens
                </button>
              )}
            </div>
          </div>
          {totals ? (
            <>
              <dl className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                {[
                  ['Cas', totals.cases],
                  ['Identiques', totals.same],
                  ['Avertis', totals.warned],
                  ['Bloqués', totals.blocked],
                  ['Conformes à l’attendu', `${totals.passed}/${totals.cases}`],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-lg bg-surface p-2">
                    <dt className="text-[11px] text-muted">{label}</dt>
                    <dd className="text-lg font-semibold tabular-nums text-ink">{value}</dd>
                  </div>
                ))}
              </dl>
              <CaseBar {...totals} />
              <p className="text-xs text-muted">
                « Bloqués » : le moteur refuse ces cas avec un diagnostic, comme attendu par le catalogue. « Conformes à l’attendu » : chaque
                cas s’est comporté comme le catalogue le prévoit.
                {totals.recordedAt && <> Suite exécutée le {new Date(totals.recordedAt).toLocaleString('fr-FR')}.</>}
              </p>
              <details className="text-xs">
                <summary className="cursor-pointer font-medium text-ink">Détail par construction ({entry.verification!.constructs.length})</summary>
                <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
                  {entry.verification!.constructs.map((c) => (
                    <li key={c.id} className="flex items-center justify-between gap-2 rounded-lg bg-surface px-2 py-1.5">
                      <span className="min-w-0 truncate text-ink" title={c.label}>{c.label}</span>
                      <span className="flex shrink-0 items-center gap-2">
                        <span className="tabular-nums text-muted">{c.same}/{c.cases}</span>
                        <Badge tone={CONSTRUCT_TONE[c.status]}>{CONSTRUCT_LABEL[c.status]}</Badge>
                      </span>
                    </li>
                  ))}
                </ul>
              </details>
            </>
          ) : (
            <p className="text-xs text-muted">Aucun résultat de la suite de conformité pour ce sens.</p>
          )}
        </div>
      )}
    </ChartFrame>
  );
}
