import { type ReactNode, useMemo } from 'react';
import type { TranslationJobRecord } from '../../types/api';
import { dailyActivity, jobStatusLabel } from '../../lib/history';
import { ChartFrame } from '../ui';

const DAYS = 14;
const STATUS_CLASS: Record<string, string> = {
  completed: 'fill-teal-500',
  blocked: 'fill-slate-400 dark:fill-slate-500',
  error: 'fill-red-500',
};
const ORDER = ['completed', 'blocked', 'error'];

/** Requests recorded in the history over the last fourteen days, by status. Only real entries. */
export function ActivityChart({
  jobs,
  state = 'ready',
  error,
  empty,
}: {
  jobs: TranslationJobRecord[];
  state?: 'loading' | 'error' | 'ready';
  error?: string;
  empty: ReactNode;
}) {
  const days = useMemo(() => dailyActivity(jobs, DAYS), [jobs]);
  const max = Math.max(1, ...days.map((d) => d.total));
  const statuses = [...new Set(days.flatMap((d) => Object.keys(d.byStatus)))].sort((a, b) => rank(a) - rank(b));
  const recent = days.reduce((n, d) => n + d.total, 0);
  const W = 28;
  const H = 110;

  return (
    <ChartFrame
      title="Activité récente"
      description={`Demandes de traduction enregistrées dans l’historique local, sur ${DAYS} jours.`}
      state={state === 'ready' && jobs.length === 0 ? 'empty' : state}
      error={error}
      empty={empty}
      legend={
        recent === 0 ? (
          <p>Aucune demande sur les {DAYS} derniers jours ; l’historique en garde {jobs.length} plus anciennes.</p>
        ) : (
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {statuses.map((s) => (
              <li key={s} className="inline-flex items-center gap-1.5">
                <svg width="10" height="10" aria-hidden="true">
                  <rect width="10" height="10" rx="2" className={STATUS_CLASS[s] ?? 'fill-amber-400'} />
                </svg>
                {jobStatusLabel(s)}
              </li>
            ))}
          </ul>
        )
      }
      alternative={
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-line">
              <th className="py-1 pr-3 font-medium">Jour</th>
              <th className="py-1 pr-3 font-medium">Total</th>
              <th className="py-1 font-medium">Par statut</th>
            </tr>
          </thead>
          <tbody>
            {days.filter((d) => d.total > 0).map((d) => (
              <tr key={d.day} className="border-b border-line/60">
                <td className="py-1 pr-3">{formatDay(d.day)}</td>
                <td className="py-1 pr-3 tabular-nums">{d.total}</td>
                <td className="py-1">{Object.entries(d.byStatus).map(([s, n]) => `${jobStatusLabel(s)} : ${n}`).join(', ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <svg viewBox={`0 0 ${DAYS * W} ${H + 22}`} className="h-36 w-full" role="img" aria-label={`${recent} demandes sur ${DAYS} jours`}>
        <line x1="0" x2={DAYS * W} y1={H} y2={H} className="stroke-line" />
        {days.map((d, i) => {
          let y = H;
          return (
            <g key={d.day}>
              <title>{`${formatDay(d.day)} : ${d.total} demande${d.total > 1 ? 's' : ''}${d.total ? ` (${Object.entries(d.byStatus).map(([s, n]) => `${jobStatusLabel(s)} ${n}`).join(', ')})` : ''}`}</title>
              <rect x={i * W + 2} y="0" width={W - 4} height={H} className="fill-transparent" />
              {ORDER.concat(Object.keys(d.byStatus).filter((s) => !ORDER.includes(s))).map((s) => {
                const n = d.byStatus[s] ?? 0;
                if (!n) return null;
                const h = (n / max) * (H - 8);
                y -= h;
                return <rect key={s} x={i * W + 6} y={y} width={W - 12} height={h} rx="3" className={STATUS_CLASS[s] ?? 'fill-amber-400'} />;
              })}
              {(i % 2 === 1 || i === DAYS - 1) && (
                <text x={i * W + W / 2} y={H + 15} textAnchor="middle" className="fill-muted text-[10px]">
                  {d.day.slice(8)}/{d.day.slice(5, 7)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </ChartFrame>
  );
}

function rank(status: string): number {
  const i = ORDER.indexOf(status);
  return i === -1 ? ORDER.length : i;
}

export function formatDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number);
  if (!y) return day;
  return new Date(y, m - 1, d).toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' });
}
