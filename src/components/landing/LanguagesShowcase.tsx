import { useMemo, useState } from 'react';
import { ExternalLink, FlaskConical } from 'lucide-react';
import type { CompatibilityEntry, Navigate } from '../../types/api';
import { availableDirections, directionLabel } from '../../lib/compat';
import { LINKS, type LandingStats } from '../../lib/landing';
import { languageColor, languageName, languageStyle } from '../../lib/languages';
import { ErrorState } from '../StatusView';
import { Badge, LanguageDot } from '../ui';
import { LandingSection, NavButton, SectionHeading, usePublicSite } from './shared';

const ROW = 34;
const WIDTH = 640;
const LEFT = 196;
const RIGHT = WIDTH - 196;

/** Sources on the left, targets on the right, one curve per direction the engine declares. */
function DirectionFlow({ matrix, focus, onFocus }: { matrix: CompatibilityEntry[]; focus: string | null; onFocus: (id: string | null) => void }) {
  const directions = useMemo(() => availableDirections(matrix), [matrix]);
  const degree = (id: string) => directions.filter((d) => d.source === id || d.target === id).length;
  const order = (ids: string[]) => [...ids].sort((a, b) => degree(b) - degree(a) || languageName(a).localeCompare(languageName(b)));
  const sources = order([...new Set(directions.map((d) => d.source))]);
  const targets = order([...new Set(directions.map((d) => d.target))]);
  const rows = Math.max(sources.length, targets.length);
  const height = rows * ROW + 16;
  const y = (list: string[], id: string) => 8 + ROW / 2 + list.indexOf(id) * ROW + ((rows - list.length) * ROW) / 2;
  const lit = (s: string, t: string) => !focus || focus === s || focus === t;

  const label = (id: string, x: number, yy: number, side: 'left' | 'right') => (
    <g
      key={`${side}-${id}`}
      onMouseEnter={() => onFocus(id)}
      onMouseLeave={() => onFocus(null)}
      className="cursor-default"
      opacity={!focus || focus === id || directions.some((d) => (d.source === id && d.target === focus) || (d.target === id && d.source === focus)) ? 1 : 0.35}
    >
      <circle cx={x} cy={yy} r={12} style={{ fill: languageColor(id) }} />
      <text x={x} y={yy + 3.5} textAnchor="middle" className="fill-[var(--ct-canvas)] text-[9px] font-bold">
        {languageStyle(id).abbr}
      </text>
      <text x={side === 'left' ? x - 20 : x + 20} y={yy + 4.5} textAnchor={side === 'left' ? 'end' : 'start'} className="fill-[var(--ct-ink)] text-[13px] font-medium">
        {languageName(id)}
      </text>
    </g>
  );

  return (
    <svg viewBox={`0 0 ${WIDTH} ${height}`} className="mx-auto h-auto w-full max-w-3xl" aria-hidden="true">
      {directions.map((d) => {
        const y1 = y(sources, d.source);
        const y2 = y(targets, d.target);
        const mid = (LEFT + RIGHT) / 2;
        return (
          <path
            key={`${d.source}-${d.target}`}
            d={`M ${LEFT + 14} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${RIGHT - 14} ${y2}`}
            fill="none"
            strokeWidth={lit(d.source, d.target) && focus ? 2.5 : 1.75}
            strokeLinecap="round"
            style={{ stroke: languageColor(d.source), opacity: lit(d.source, d.target) ? (focus ? 0.95 : 0.55) : 0.08, transition: 'opacity .25s' }}
          />
        );
      })}
      {sources.map((id) => label(id, LEFT, y(sources, id), 'left'))}
      {targets.map((id) => label(id, RIGHT, y(targets, id), 'right'))}
    </svg>
  );
}

export function LanguagesShowcase({
  matrix,
  stats,
  state,
  error,
  onRetry,
  onNavigate,
  snapshot,
}: {
  matrix: CompatibilityEntry[];
  stats: LandingStats | null;
  state: 'loading' | 'error' | 'ready';
  error?: string | null;
  onRetry: () => void;
  onNavigate: Navigate;
  /** On the public site: the engine and the release the matrix was read from. */
  snapshot?: { engineVersion: string; release: string };
}) {
  const site = usePublicSite();
  const [focus, setFocus] = useState<string | null>(null);
  const directions = useMemo(() => availableDirections(matrix), [matrix]);
  const bySource = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const d of directions) map.set(d.source, [...(map.get(d.source) ?? []), d.target]);
    return [...map.entries()].sort((a, b) => b[1].length - a[1].length || languageName(a[0]).localeCompare(languageName(b[0])));
  }, [directions]);

  return (
    <LandingSection id="langages" labelledBy="langages-title" className="space-y-10">
      <SectionHeading
        id="langages-title"
        eyebrow="Les langages"
        title="Des sens de traduction, pas une promesse universelle."
        lead={
          site && snapshot
            ? `Relevé dans le moteur ${snapshot.engineVersion} de la préversion ${snapshot.release} : chaque courbe est un sens qu’il déclare savoir traduire, sur un sous-ensemble de chaque langage.`
            : 'Ce que vous voyez ici est lu en direct dans le moteur local : chaque courbe est un sens qu’il déclare savoir traduire, sur un sous-ensemble de chaque langage.'
        }
      />

      {state === 'error' ? (
        <ErrorState title="Moteur indisponible" message={error ?? 'Impossible de lire les sens de traduction du moteur local.'} onRetry={onRetry} />
      ) : state === 'loading' || !stats ? (
        <div role="status" aria-label="Chargement des sens de traduction" className="space-y-3">
          <div className="ct-pulse h-64 rounded-3xl bg-raised" />
          <div className="ct-pulse h-10 w-2/3 rounded-xl bg-raised" />
        </div>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-3">
            <p className="rounded-2xl border border-line bg-surface px-4 py-2.5 text-sm text-ink">
              <span className="text-2xl font-semibold tabular-nums">{stats.directions}</span> sens
            </p>
            <p className="rounded-2xl border border-line bg-surface px-4 py-2.5 text-sm text-ink">
              <span className="text-2xl font-semibold tabular-nums">{stats.languages.length}</span> langages
            </p>
            {stats.allExperimental && (
              <p className="flex items-center gap-2 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm font-medium text-warn">
                <FlaskConical className="h-4 w-4 shrink-0" aria-hidden="true" />
                Tous les sens sont expérimentaux
              </p>
            )}
          </div>

          <div className="hidden rounded-3xl border border-line bg-surface p-4 sm:block sm:p-6">
            <div className="mb-2 flex justify-between px-2 text-[11px] font-semibold uppercase tracking-wider text-muted" aria-hidden="true">
              <span>Langage source</span>
              <span>Langage cible</span>
            </div>
            <DirectionFlow matrix={matrix} focus={focus} onFocus={setFocus} />
          </div>

          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-ink">{site ? 'Les sens, par langage source' : 'Essayer un sens'}</h3>
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {bySource.map(([source, targets]) => (
                <li key={source} className="rounded-2xl border border-line bg-surface p-4" onMouseEnter={() => setFocus(source)} onMouseLeave={() => setFocus(null)}>
                  <p className="flex items-center gap-2 text-sm font-semibold text-ink">
                    <LanguageDot id={source} />
                    Depuis {languageName(source)}
                  </p>
                  <ul className="mt-2.5 flex flex-wrap gap-1.5" aria-label={`Sens depuis ${languageName(source)}`}>
                    {targets.map((target) => {
                      const status = directions.find((d) => d.source === source && d.target === target)?.status;
                      if (site) {
                        return (
                          <li key={target}>
                            <span
                              aria-label={`${directionLabel(source, target)}${status === 'experimental' ? ' (expérimental)' : ''}`}
                              className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-line bg-canvas px-3 py-1 text-xs font-medium text-ink"
                            >
                              <span aria-hidden="true">→</span>
                              <LanguageDot id={target} size={8} />
                              <span aria-hidden="true">{languageName(target)}</span>
                            </span>
                          </li>
                        );
                      }
                      return (
                        <li key={target}>
                          <button
                            type="button"
                            data-nav="translate"
                            onClick={() => onNavigate('translate', { source, target })}
                            onFocus={() => setFocus(source)}
                            onBlur={() => setFocus(null)}
                            aria-label={`Essayer ${directionLabel(source, target)}${status === 'experimental' ? ' (expérimental)' : ''}`}
                            className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-line bg-canvas px-3 py-1 text-xs font-medium text-ink transition hover:border-indigo-400 hover:bg-raised"
                          >
                            <span aria-hidden="true">→</span>
                            <LanguageDot id={target} size={8} />
                            {languageName(target)}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </li>
              ))}
            </ul>
          </div>

          <div className="flex flex-col items-start gap-3 rounded-2xl border border-line bg-surface p-4 md:flex-row md:items-center">
            <Badge tone="warn">expérimental</Badge>
            <p className="min-w-0 text-sm text-muted md:flex-1">
              Expérimental : chaque sens se limite à un sous-ensemble de ses langages et peut encore évoluer. L’état du moteur détaille, construction par construction, ce qui est traduit, partiel ou bloqué.
            </p>
            {site ? (
              <a
                href={LINKS.supportDetail}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex min-h-11 items-center gap-2 whitespace-nowrap rounded-xl px-4 py-2 text-sm font-semibold text-accent transition hover:bg-indigo-500/10"
              >
                Voir le détail par sens
                <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="sr-only"> (nouvel onglet)</span>
              </a>
            ) : (
              <NavButton to="engine" onNavigate={onNavigate} variant="ghost">
                Voir le détail par sens
              </NavButton>
            )}
          </div>
        </div>
      )}
    </LandingSection>
  );
}
