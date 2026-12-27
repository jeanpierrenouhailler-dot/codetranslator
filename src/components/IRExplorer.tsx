import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { ChevronDown, ChevronRight, Crosshair } from 'lucide-react';
import {
  childrenOf,
  describe,
  findByKey,
  inspectIr,
  irStats,
  type IrLevel,
  type IrNode,
  type IrRaw,
  pathTo,
  properties,
  provenanceOf,
  ROLE_LABEL,
  rootNode,
  TYPE_LABEL,
  visibleChildren,
} from '../lib/irTree';
import type { MappingEntry } from '../types/mapping';
import { STATE_LABEL, targetLabel } from '../lib/mapping';
import { understandIrNode } from '../lib/understand';
import { markMilestone } from '../lib/progress';
import { NoticeBanner } from './StatusView';
import { UnderstandButton } from './Understand';
import { Badge } from './ui';

const PAGE = 100;

const LEVELS: Array<{ id: IrLevel; label: string; help: string }> = [
  { id: 'simple', label: 'Simple', help: 'Les grandes parties du programme, en mots de tous les jours.' },
  { id: 'structured', label: 'Structurée', help: 'Types de nœuds, rôles et propriétés essentielles.' },
  { id: 'expert', label: 'Experte', help: 'Toute la structure réelle : identifiants, attributs, positions, JSON.' },
];

const TYPE_TONE: Record<string, string> = {
  module: 'bg-indigo-500/15 text-accent',
  function: 'bg-violet-500/15 text-transform',
  method: 'bg-violet-500/15 text-transform',
  class: 'bg-violet-500/15 text-transform',
  statement: 'bg-teal-500/10 text-success',
  return: 'bg-teal-500/10 text-success',
  condition: 'bg-teal-500/10 text-success',
  loop: 'bg-teal-500/10 text-success',
  exception: 'bg-amber-500/15 text-warn',
};

interface Row {
  node: IrNode;
  expandable: boolean;
  /** Only for the "show more" row of a long list. */
  more?: { parentKey: string; hidden: number };
}

export function IRExplorer({
  ir,
  entries,
  sourceCode,
  onShowInComparison,
  revealRequest,
}: {
  ir: unknown;
  entries: MappingEntry[] | null;
  sourceCode: string;
  onShowInComparison?: (irId: string) => void;
  /** Opens the tree on the node of this IR id (from the comparison). */
  revealRequest?: { id: string; key: number } | null;
}) {
  const inspection = useMemo(() => inspectIr(ir), [ir]);
  const [level, setLevel] = useState<IrLevel>('simple');
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(['module']));
  const [pages, setPages] = useState<Record<string, number>>({});
  const [selectedKey, setSelectedKey] = useState<string>('module');
  const [focusKey, setFocusKey] = useState<string>('module');
  const treeRef = useRef<HTMLUListElement>(null);

  const doc = inspection.state === 'unknown' ? null : (ir as IrRaw);
  const stats = useMemo(() => (doc ? irStats(doc) : null), [doc]);
  const byId = useMemo(() => new Map((entries ?? []).map((e) => [e.ir_id, e])), [entries]);

  const rows = useMemo(() => {
    if (!doc) return [] as Row[];
    const out: Row[] = [];
    const visit = (node: IrNode) => {
      const kids = visibleChildren(node, level);
      out.push({ node, expandable: kids.length > 0 });
      if (!expanded.has(node.key)) return;
      const limit = pages[node.key] ?? PAGE;
      kids.slice(0, limit).forEach(visit);
      if (kids.length > limit) out.push({ node: { ...node, key: `${node.key}#more` }, expandable: false, more: { parentKey: node.key, hidden: kids.length - limit } });
    };
    visit(rootNode(doc));
    return out;
  }, [doc, level, expanded, pages]);

  const selected = useMemo(() => (doc ? findByKey(doc, selectedKey) ?? rootNode(doc) : null), [doc, selectedKey]);

  useEffect(() => {
    treeRef.current?.querySelector<HTMLElement>(`[data-key="${CSS.escape(focusKey)}"]`)?.focus();
  }, [focusKey]);

  useEffect(() => {
    if (!revealRequest || !doc) return;
    const path = pathTo(doc, revealRequest.id);
    if (!path) return;
    setLevel((l) => (l === 'simple' ? 'structured' : l));
    setExpanded((prev) => new Set([...prev, ...path.slice(0, -1)]));
    setSelectedKey(path[path.length - 1]);
    setFocusKey(path[path.length - 1]);
    markMilestone('ir_seen');
  }, [revealRequest, doc]);

  if (inspection.state === 'unknown') {
    return (
      <NoticeBanner tone="unavailable" title="IR inconnue">
        {inspection.reason} Rien n’est affiché plutôt qu’une structure supposée.
      </NoticeBanner>
    );
  }

  const toggle = (key: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const select = (node: IrNode) => {
    setSelectedKey(node.key);
    setFocusKey(node.key);
    if (node.type !== 'module') markMilestone('ir_seen');
  };

  const onKey = (event: KeyboardEvent<HTMLLIElement>, index: number) => {
    const row = rows[index];
    const move = (to: number) => {
      const target = rows[Math.max(0, Math.min(rows.length - 1, to))];
      if (target) setFocusKey(target.node.key);
    };
    if (event.key === 'ArrowDown') move(index + 1);
    else if (event.key === 'ArrowUp') move(index - 1);
    else if (event.key === 'Home') move(0);
    else if (event.key === 'End') move(rows.length - 1);
    else if (event.key === 'ArrowRight' && row.expandable && !expanded.has(row.node.key)) toggle(row.node.key);
    else if (event.key === 'ArrowLeft' && expanded.has(row.node.key)) toggle(row.node.key);
    else if (event.key === 'Enter' || event.key === ' ') {
      if (row.more) setPages((p) => ({ ...p, [row.more!.parentKey]: (p[row.more!.parentKey] ?? PAGE) + PAGE }));
      else select(row.node);
    } else return;
    event.preventDefault();
  };

  const entry = selected?.id ? byId.get(selected.id) ?? null : null;
  const version = inspection.version;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="radiogroup" aria-label="Niveau de détail de l’IR" className="inline-flex rounded-xl bg-raised p-1">
          {LEVELS.map((l) => (
            <button
              key={l.id}
              type="button"
              role="radio"
              aria-checked={level === l.id}
              title={l.help}
              onClick={() => setLevel(l.id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium ${level === l.id ? 'bg-surface text-ink shadow-sm' : 'text-muted hover:text-ink'}`}
            >
              {l.label}
            </button>
          ))}
        </div>
        <p className="text-[11px] text-muted">
          IR {version}
          {!inspection.known && ' (version non reconnue par l’interface : affichage générique)'}
          {stats ? ` · ${stats.total} nœuds` : ''} · lecture seule
        </p>
      </div>
      <p className="text-xs text-muted">{LEVELS.find((l) => l.id === level)!.help}</p>

      {inspection.state === 'empty' && (
        <NoticeBanner tone="info" title="IR vide">
          Le moteur a produit un module sans import, fonction, classe ni instruction : il n’y a rien à explorer.
        </NoticeBanner>
      )}

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="max-h-[460px] overflow-auto rounded-xl border border-line bg-surface p-1.5">
          <ul ref={treeRef} role="tree" aria-label="Arbre de l’IR" className="space-y-0.5 text-xs">
            {rows.map((row, index) => {
              if (row.more) {
                return (
                  <li
                    key={row.node.key}
                    role="treeitem"
                    aria-level={row.node.depth + 2}
                    aria-selected={false}
                    data-key={row.node.key}
                    tabIndex={focusKey === row.node.key ? 0 : -1}
                    onKeyDown={(e) => onKey(e, index)}
                    onClick={() => setPages((p) => ({ ...p, [row.more!.parentKey]: (p[row.more!.parentKey] ?? PAGE) + PAGE }))}
                    className="cursor-pointer rounded-lg px-2 py-1 text-accent hover:bg-raised"
                    style={{ paddingLeft: `${(row.node.depth + 1) * 14 + 8}px` }}
                  >
                    Afficher {Math.min(PAGE, row.more.hidden)} de plus ({row.more.hidden} restants)
                  </li>
                );
              }
              const { node } = row;
              const open = expanded.has(node.key);
              const isSelected = node.key === selectedKey;
              const mapped = node.id ? byId.get(node.id) : undefined;
              return (
                <li
                  key={node.key}
                  role="treeitem"
                  aria-level={node.depth + 1}
                  aria-expanded={row.expandable ? open : undefined}
                  aria-selected={isSelected}
                  data-key={node.key}
                  tabIndex={focusKey === node.key ? 0 : -1}
                  onKeyDown={(e) => onKey(e, index)}
                  onClick={() => select(node)}
                  className={`flex cursor-pointer items-center gap-1.5 rounded-lg py-1 pr-2 outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
                    isSelected ? 'bg-violet-500/10 text-ink' : 'text-ink hover:bg-raised'
                  }`}
                  style={{ paddingLeft: `${node.depth * 14 + 4}px` }}
                >
                  {row.expandable ? (
                    <button
                      type="button"
                      tabIndex={-1}
                      aria-label={open ? 'Réduire' : 'Développer'}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggle(node.key);
                      }}
                      className="grid h-4 w-4 shrink-0 place-items-center rounded text-muted hover:text-ink"
                    >
                      {open ? <ChevronDown className="h-3 w-3" aria-hidden="true" /> : <ChevronRight className="h-3 w-3" aria-hidden="true" />}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" aria-hidden="true" />
                  )}
                  {level !== 'simple' && (
                    <span className={`shrink-0 rounded px-1 py-px text-[10px] font-semibold ${TYPE_TONE[node.type] ?? 'bg-raised text-muted'}`}>
                      {TYPE_LABEL[node.type]}
                    </span>
                  )}
                  {node.role && level !== 'simple' && <span className="shrink-0 text-[10px] text-muted">{ROLE_LABEL[node.role] ?? node.role}</span>}
                  <span className="min-w-0 truncate">{describe(node, level)}</span>
                  {mapped && (mapped.state === 'exact' || mapped.state === 'multiple') && (
                    <span className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full bg-transform" title="Correspondance connue dans le code cible" aria-hidden="true" />
                  )}
                </li>
              );
            })}
          </ul>
        </div>

        {selected && (
          <IRNodeDetails
            node={selected}
            level={level}
            entry={entry}
            version={version}
            ir={doc!}
            sourceCode={sourceCode}
            onShowInComparison={onShowInComparison}
          />
        )}
      </div>
    </div>
  );
}

function IRNodeDetails({
  node,
  level,
  entry,
  version,
  ir,
  sourceCode,
  onShowInComparison,
}: {
  node: IrNode;
  level: IrLevel;
  entry: MappingEntry | null;
  version: string;
  ir: IrRaw;
  sourceCode: string;
  onShowInComparison?: (irId: string) => void;
}) {
  const snippet = node.location ? sourceCode.split('\n').slice(node.location.start.line - 1, node.location.end.line).join('\n') : null;
  const props = properties(node);
  const children = childrenOf(node);
  const provenance = node.type === 'module' ? provenanceOf(ir) : [];
  return (
    <section aria-label="Détails du nœud" className="space-y-3 rounded-xl border border-line bg-surface p-3 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">{TYPE_LABEL[node.type]}</p>
          <p className="break-words text-sm font-semibold text-ink">{describe(node, level)}</p>
        </div>
        <UnderstandButton build={() => understandIrNode(node, level, entry, version)} />
      </div>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1">
        <dt className="text-muted">Version de l’IR</dt>
        <dd className="text-ink">{version}</dd>
        {level !== 'simple' && (
          <>
            <dt className="text-muted">Identifiant</dt>
            <dd className="break-all font-mono text-ink">{node.id ?? 'absent'}</dd>
            {node.role && (
              <>
                <dt className="text-muted">Champ</dt>
                <dd className="font-mono text-ink">{node.role}</dd>
              </>
            )}
          </>
        )}
        <dt className="text-muted">Dans le source</dt>
        <dd className="text-ink">
          {node.location ? `ligne ${node.location.start.line}, col. ${node.location.start.column} → ligne ${node.location.end.line}, col. ${node.location.end.column}` : 'position non connue'}
        </dd>
        <dt className="text-muted">Dans la cible</dt>
        <dd className="text-ink">
          {entry ? (
            <span className="flex flex-wrap items-center gap-1.5">
              <Badge tone={entry.state === 'exact' || entry.state === 'multiple' ? 'success' : entry.state === 'partial' ? 'warn' : 'muted'}>{STATE_LABEL[entry.state]}</Badge>
              {entry.targets.length > 0 && <span>{targetLabel(entry)}</span>}
            </span>
          ) : (
            'Correspondance précise non disponible'
          )}
        </dd>
      </dl>
      {snippet && (
        <pre className="max-h-32 overflow-auto rounded-lg border border-line bg-raised px-2.5 py-1.5 font-mono text-[11px] text-ink" aria-label="Extrait du source">
          {snippet}
        </pre>
      )}
      <div className="flex flex-wrap gap-2">
        {entry && entry.state !== 'unavailable' && onShowInComparison && (
          <button
            type="button"
            onClick={() => onShowInComparison(entry.ir_id)}
            className="inline-flex items-center gap-1 rounded-lg border border-line px-2 py-1 font-medium text-accent hover:bg-raised"
          >
            <Crosshair className="h-3 w-3" aria-hidden="true" />
            Voir ligne par ligne
          </button>
        )}
      </div>
      {level !== 'simple' && props.length > 0 && (
        <div>
          <p className="mb-1 font-semibold text-muted">Propriétés</p>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono">
            {props
              .filter(([k]) => level === 'expert' || k !== 'id')
              .map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted">{k}</dt>
                  <dd className="break-all text-ink">{v}</dd>
                </div>
              ))}
          </dl>
        </div>
      )}
      {children.length > 0 && level !== 'simple' && (
        <p className="text-muted">
          {children.length} enfant{children.length > 1 ? 's' : ''} :{' '}
          {Object.entries(
            children.reduce<Record<string, number>>((acc, c) => ({ ...acc, [c.role ?? '?']: (acc[c.role ?? '?'] ?? 0) + 1 }), {})
          )
            .map(([role, n]) => `${ROLE_LABEL[role] ?? role} (${n})`)
            .join(', ')}
        </p>
      )}
      {provenance.length > 0 && level !== 'simple' && (
        <div>
          <p className="mb-1 font-semibold text-muted">Origine (provenance du module)</p>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono">
            {provenance.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted">{k}</dt>
                <dd className="break-all text-ink">{v}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      {level === 'expert' && (
        <details>
          <summary className="cursor-pointer font-medium text-muted hover:text-ink">JSON du nœud (lecture seule)</summary>
          <pre className="mt-1 max-h-72 overflow-auto rounded-lg border border-line bg-raised p-2 font-mono text-[10.5px] leading-4 text-ink">
            {JSON.stringify(node.raw, null, 2)}
          </pre>
        </details>
      )}
    </section>
  );
}

export type { IrLevel };
