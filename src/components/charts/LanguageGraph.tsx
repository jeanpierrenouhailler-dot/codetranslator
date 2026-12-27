import { useMemo, useState } from 'react';
import type { CompatibilityEntry, LanguageAdapterInfo } from '../../types/api';
import { availableDirections, directionLabel, languagesInPlay } from '../../lib/compat';
import { circleLayout, curvedLink } from '../../lib/geometry';
import { languageColor, languageName, languageStyle } from '../../lib/languages';
import { Badge, ChartFrame } from '../ui';

const SIZE = 520;
const CENTER = { x: SIZE / 2, y: SIZE / 2 };
const RADIUS = 190;
const NODE = 20;

/**
 * Languages as nodes, directions as oriented links: built from the engine's compatibility
 * matrix only. Focus or hover a language to isolate what it translates to and from.
 */
export function LanguageGraph({
  matrix,
  languages,
  state = 'ready',
  error,
  onPick,
}: {
  matrix: CompatibilityEntry[];
  languages: LanguageAdapterInfo[];
  state?: 'loading' | 'error' | 'ready';
  error?: string;
  onPick?: (source: string, target: string) => void;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const focus = hover ?? selected;
  const directions = useMemo(() => availableDirections(matrix), [matrix]);
  const { active, idle } = useMemo(() => languagesInPlay(matrix, languages), [matrix, languages]);
  // Order around the circle: most connected first, so that busy links stay short.
  const order = useMemo(() => {
    const degree = (id: string) => directions.filter((d) => d.source === id || d.target === id).length;
    const sorted = [...active].sort((a, b) => degree(b) - degree(a) || languageName(a).localeCompare(languageName(b)));
    // Alternate around the circle so that hubs do not sit side by side.
    const result: string[] = [];
    sorted.forEach((id, i) => (i % 2 === 0 ? result.push(id) : result.splice(Math.ceil(result.length / 2), 0, id)));
    return result;
  }, [active, directions]);
  const placed = useMemo(() => circleLayout(order, CENTER, RADIUS), [order]);
  const allExperimental = directions.length > 0 && directions.every((d) => d.status === 'experimental');

  const out = focus ? directions.filter((d) => d.source === focus) : [];
  const into = focus ? directions.filter((d) => d.target === focus) : [];
  const sources = [...new Set(directions.map((d) => d.source))];

  return (
    <ChartFrame
      title="Graphe des langages"
      description={
        <>
          Chaque flèche est un sens que le moteur sait traduire, lu dans sa matrice de compatibilité. {directions.length} sens entre{' '}
          {active.length} langages.
        </>
      }
      actions={allExperimental ? <Badge tone="warn">Tous expérimentaux</Badge> : undefined}
      state={state === 'ready' && directions.length === 0 ? 'empty' : state}
      error={error}
      empty="Le moteur ne déclare aucun sens disponible."
      legend={
        <div className="space-y-1">
          <p>
            Flèche : de la source vers la cible, de la couleur de la source. Tirets : sens <strong>expérimental</strong> (statut déclaré par le
            moteur). Survolez ou parcourez les langages au clavier pour isoler leurs liens.
          </p>
          {idle.length > 0 && <p>Connecteurs sans sens de traduction : {idle.map(languageName).join(', ')}.</p>}
        </div>
      }
      alternative={
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-line">
              <th className="py-1 pr-3 font-medium">Source</th>
              <th className="py-1 font-medium">Cibles</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s} className="border-b border-line/60">
                <td className="py-1 pr-3">{languageName(s)}</td>
                <td className="py-1">
                  {directions
                    .filter((d) => d.source === s)
                    .map((d) => `${languageName(d.target)} (${d.status === 'experimental' ? 'expérimental' : d.status})`)
                    .join(', ')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_15rem]">
        <svg
          viewBox={`-80 -10 ${SIZE + 160} ${SIZE + 20}`}
          className="mx-auto h-auto max-h-[560px] w-full max-w-[680px]"
          role="group"
          aria-label={`Graphe : ${directions.length} sens de traduction entre ${active.length} langages`}
          onMouseLeave={() => setHover(null)}
        >
          <defs>
            {sources.map((s) => (
              <marker key={s} id={`arrow-${s}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0 0L10 5L0 10z" style={{ fill: languageColor(s) }} />
              </marker>
            ))}
          </defs>
          <circle cx={CENTER.x} cy={CENTER.y} r={RADIUS} fill="none" className="stroke-line" strokeDasharray="2 6" />
          {directions.map((d) => {
            const from = placed.get(d.source);
            const to = placed.get(d.target);
            if (!from || !to) return null;
            const lit = focus === null || focus === d.source || focus === d.target;
            return (
              <path
                key={`${d.source}-${d.target}`}
                d={curvedLink(from, to, CENTER, NODE + 3, d.source < d.target ? 1 : -1)}
                fill="none"
                strokeWidth={focus && lit ? 2.6 : 1.6}
                strokeDasharray={d.status === 'experimental' ? '5 4' : undefined}
                markerEnd={`url(#arrow-${d.source})`}
                style={{ stroke: languageColor(d.source), opacity: lit ? 0.95 : 0.08, transition: 'opacity .2s' }}
              >
                <title>{`${directionLabel(d.source, d.target)} · ${d.status === 'experimental' ? 'expérimental' : d.status}`}</title>
              </path>
            );
          })}
          {order.map((id) => {
            const p = placed.get(id)!;
            const right = Math.cos(p.angle) > 0.2;
            const left = Math.cos(p.angle) < -0.2;
            const lx = p.x + Math.cos(p.angle) * (NODE + 10);
            const ly = p.y + Math.sin(p.angle) * (NODE + 12) + 4;
            const dim = focus !== null && focus !== id && !out.some((d) => d.target === id) && !into.some((d) => d.source === id);
            const label = `${languageName(id)} : vers ${directions.filter((d) => d.source === id).map((d) => languageName(d.target)).join(', ') || 'aucune cible'} ; depuis ${
              directions.filter((d) => d.target === id).map((d) => languageName(d.source)).join(', ') || 'aucune source'
            }`;
            return (
              <g
                key={id}
                tabIndex={0}
                role="button"
                aria-label={label}
                aria-pressed={selected === id}
                className="cursor-pointer outline-none"
                style={{ opacity: dim ? 0.3 : 1, transition: 'opacity .2s' }}
                onMouseEnter={() => setHover(id)}
                onFocus={() => setSelected(id)}
                onClick={() => setSelected(selected === id ? null : id)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setSelected(null);
                }}
              >
                <title>{label}</title>
                <circle cx={p.x} cy={p.y} r={NODE + 5} className={focus === id ? 'fill-indigo-500/15' : 'fill-transparent'} />
                <circle cx={p.x} cy={p.y} r={NODE} className="fill-surface" strokeWidth={3} style={{ stroke: languageColor(id) }} />
                <text x={p.x} y={p.y + 4} textAnchor="middle" className="fill-ink text-[12px] font-semibold">
                  {languageStyle(id).abbr}
                </text>
                <text x={lx} y={ly} textAnchor={right ? 'start' : left ? 'end' : 'middle'} className="fill-ink text-[16px] font-medium">
                  {languageName(id)}
                </text>
              </g>
            );
          })}
        </svg>
        <div aria-live="polite" className="rounded-xl bg-raised p-3 text-xs text-muted lg:self-center">
          {focus ? (
            <div className="space-y-2">
              <p className="text-sm font-semibold text-ink">{languageName(focus)}</p>
              <p>
                <span className="font-medium text-ink">Traduit vers</span> : {out.length ? '' : 'aucune cible pour l’instant.'}
              </p>
              <ul className="flex flex-wrap gap-1">
                {out.map((d) => (
                  <li key={d.target}>
                    <button
                      type="button"
                      onClick={() => onPick?.(d.source, d.target)}
                      disabled={!onPick}
                      className="rounded-full border border-line bg-surface px-2 py-0.5 text-ink hover:border-indigo-400 disabled:cursor-default"
                      title={onPick ? `Essayer ${directionLabel(d.source, d.target)}` : undefined}
                    >
                      {languageName(d.target)}
                    </button>
                  </li>
                ))}
              </ul>
              <p>
                <span className="font-medium text-ink">Reçoit depuis</span> : {into.length ? into.map((d) => languageName(d.source)).join(', ') : 'aucune source.'}
              </p>
            </div>
          ) : (
            <p>Choisissez un langage dans le graphe pour voir ses sens de traduction.</p>
          )}
        </div>
      </div>
    </ChartFrame>
  );
}
