import { useMemo, useState } from 'react';
import type { CompatibilityEntry } from '../../types/api';
import { groupBy } from '../../lib/compat';
import { ringArcs } from '../../lib/geometry';
import { languageColor, languageName } from '../../lib/languages';
import { ChartFrame, LanguageDot } from '../ui';

const C = { x: 100, y: 100 };

/**
 * How the engine's directions are spread over languages, as sources or as targets. It measures
 * what the engine can do, not what people use: there is no usage figure behind it.
 */
export function RingChart({ matrix, state = 'ready', error }: { matrix: CompatibilityEntry[]; state?: 'loading' | 'error' | 'ready'; error?: string }) {
  const [by, setBy] = useState<'target' | 'source'>('target');
  const [hover, setHover] = useState<string | null>(null);
  const groups = useMemo(() => groupBy(matrix, by), [matrix, by]);
  const total = groups.reduce((n, g) => n + g.others.length, 0);
  const arcs = useMemo(() => ringArcs(groups.map((g) => ({ id: g.language, value: g.others.length })), C, 92, 58), [groups]);
  const shown = groups.find((g) => g.language === hover);

  return (
    <ChartFrame
      title={by === 'target' ? 'Sens par langage cible' : 'Sens par langage source'}
      description="Répartition des sens que le moteur sait traduire. Ce n’est pas une mesure d’usage."
      state={state === 'ready' && total === 0 ? 'empty' : state}
      error={error}
      empty="Aucun sens disponible."
      actions={
        <div role="radiogroup" aria-label="Regrouper par" className="inline-flex rounded-lg bg-raised p-0.5 text-xs">
          {(['target', 'source'] as const).map((value) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={by === value}
              onClick={() => setBy(value)}
              className={`rounded-md px-2.5 py-1 font-medium ${by === value ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink'}`}
            >
              {value === 'target' ? 'Cibles' : 'Sources'}
            </button>
          ))}
        </div>
      }
      alternative={
        <ul className="space-y-0.5">
          {groups.map((g) => (
            <li key={g.language}>
              {languageName(g.language)} : {g.others.length} sens ({by === 'target' ? 'depuis' : 'vers'} {g.others.map(languageName).join(', ')})
            </li>
          ))}
        </ul>
      }
    >
      <div className="flex flex-col items-center gap-4 sm:flex-row">
        <svg viewBox="0 0 200 200" className="h-44 w-44 shrink-0" role="img" aria-label={`${total} sens répartis sur ${groups.length} langages`}>
          {arcs.map((a) => (
            <path
              key={a.id}
              d={a.path}
              style={{ fill: languageColor(a.id), opacity: hover && hover !== a.id ? 0.3 : 1, transition: 'opacity .2s' }}
              onMouseEnter={() => setHover(a.id)}
              onMouseLeave={() => setHover(null)}
            >
              <title>{`${languageName(a.id)} : ${a.value} sens`}</title>
            </path>
          ))}
          <text x={C.x} y={C.y - 2} textAnchor="middle" className="fill-ink text-[28px] font-semibold">
            {shown ? shown.others.length : total}
          </text>
          <text x={C.x} y={C.y + 18} textAnchor="middle" className="fill-muted text-[11px]">
            {shown ? languageName(shown.language) : 'sens'}
          </text>
        </svg>
        <ul className="grid w-full grid-cols-2 gap-x-3 gap-y-1 text-xs">
          {groups.map((g) => (
            <li
              key={g.language}
              tabIndex={0}
              onMouseEnter={() => setHover(g.language)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(g.language)}
              onBlur={() => setHover(null)}
              className={`flex items-center justify-between gap-2 rounded-md px-1.5 py-0.5 ${hover === g.language ? 'bg-raised' : ''}`}
              title={`${by === 'target' ? 'Depuis' : 'Vers'} ${g.others.map(languageName).join(', ')}`}
            >
              <span className="inline-flex min-w-0 items-center gap-1.5 text-ink">
                <LanguageDot id={g.language} size={8} />
                <span className="truncate">{languageName(g.language)}</span>
              </span>
              <span className="tabular-nums text-muted">{g.others.length}</span>
            </li>
          ))}
        </ul>
      </div>
    </ChartFrame>
  );
}
