import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, GitCompareArrows, Network, RotateCcw, Waypoints } from 'lucide-react';
import { CodeSurface, type CodeHighlight } from './CodeSurface';
import { IRExplorer } from './IRExplorer';
import { NoticeBanner } from './StatusView';
import { UnderstandButton, UnderstandingBody } from './Understand';
import { Badge, ROW_MESSAGE, SECONDARY } from './ui';
import { requestTranslationMapping } from '../lib/api';
import {
  diagnosticsOf,
  entriesAtTarget,
  entryAt,
  entryForDiagnostic,
  entryTitle,
  navigable,
  neighbour,
  relations,
  sourceLabel,
  STATE_HELP,
  STATE_LABEL,
  targetLabel,
  usableMapping,
} from '../lib/mapping';
import { understandDiagnostic, understandTransformation } from '../lib/understand';
import { SEVERITY_LABEL } from '../lib/explain';
import { languageName, languageStyle } from '../lib/languages';
import { markMilestone } from '../lib/progress';
import type { TranslationOutcome } from '../types/api';
import type { MappingEntry, TranslationMapping } from '../types/mapping';

export interface InsightRequest {
  source_language: string;
  target_language: string;
  file_path: string;
  content: string;
}

type View = 'lines' | 'ir';

const STATE_TONE: Record<string, 'success' | 'warn' | 'muted' | 'danger' | 'transform'> = {
  exact: 'success',
  multiple: 'transform',
  partial: 'warn',
  unavailable: 'muted',
  none: 'muted',
  not_translated: 'muted',
  error: 'danger',
};

/**
 * Understand a translation: the two codes side by side with the correspondences recorded by the engine,
 * and the real IR. Nothing is loaded before a view is opened.
 */
export function TranslationInsight({ request, outcome, isDark }: { request: InsightRequest; outcome: TranslationOutcome; isDark: boolean }) {
  const [view, setView] = useState<View | null>(null);
  const [mapping, setMapping] = useState<TranslationMapping | null>(null);
  const [mappingError, setMappingError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [irReveal, setIrReveal] = useState<{ id: string; key: number } | null>(null);
  const translated = outcome.translated_code ?? null;

  const loadMapping = useCallback(async () => {
    if (!translated || mapping || loading) return;
    setLoading(true);
    setMappingError(null);
    try {
      setMapping(await requestTranslationMapping(request));
    } catch (err) {
      setMappingError(err instanceof Error ? err.message : 'Correspondances indisponibles.');
    } finally {
      setLoading(false);
    }
  }, [translated, mapping, loading, request]);

  const open = (next: View) => {
    setView(next);
    void loadMapping();
  };

  const usable = useMemo(() => (mapping ? usableMapping(mapping, translated) : null), [mapping, translated]);
  const entries = usable?.ok ? usable.entries : null;

  const tab = (id: View, label: string, Icon: typeof Network, help: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={view === id}
      onClick={() => open(id)}
      data-demo-id={`comprendre-${id}`}
      className={`flex min-w-0 flex-1 items-start gap-2.5 rounded-xl border p-3 text-left transition-colors ${
        view === id ? 'border-violet-400 bg-violet-500/10' : 'border-line bg-surface hover:border-violet-300'
      }`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0 text-transform" aria-hidden="true" />
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-ink">{label}</span>
        <span className="block text-xs text-muted">{help}</span>
      </span>
    </button>
  );

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Comprendre la transformation" className="flex flex-col gap-2 sm:flex-row">
        {tab('lines', 'Ligne par ligne', GitCompareArrows, 'Sélectionnez une instruction : sa forme dans la cible s’allume, avec ce qui a changé et pourquoi.')}
        {tab('ir', 'Explorer l’IR', Network, 'La représentation intermédiaire réelle, de la vue simple à la vue experte.')}
      </div>

      {view === 'lines' && (
        <LineByLine
          request={request}
          outcome={outcome}
          isDark={isDark}
          loading={loading}
          error={mappingError}
          mapping={mapping}
          entries={entries}
          selectedId={selectedId}
          onSelect={setSelectedId}
          onShowInIr={(id) => {
            setView('ir');
            setIrReveal({ id, key: Date.now() });
          }}
        />
      )}
      {view === 'ir' &&
        (outcome.ir_module ? (
          <IRExplorer
            ir={outcome.ir_module}
            entries={entries}
            sourceCode={request.content}
            revealRequest={irReveal}
            onShowInComparison={(id) => {
              setSelectedId(id);
              setView('lines');
            }}
          />
        ) : (
          <NoticeBanner tone="info" title="Pas d’IR">
            Le moteur n’a pas produit d’IR pour ce code (lecture impossible) : il n’y a rien à explorer.
          </NoticeBanner>
        ))}
    </div>
  );
}

function LineByLine({
  request,
  outcome,
  isDark,
  loading,
  error,
  mapping,
  entries,
  selectedId,
  onSelect,
  onShowInIr,
}: {
  request: InsightRequest;
  outcome: TranslationOutcome;
  isDark: boolean;
  loading: boolean;
  error: string | null;
  mapping: TranslationMapping | null;
  entries: MappingEntry[] | null;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onShowInIr: (id: string) => void;
}) {
  const translated = outcome.translated_code ?? null;
  const order = useMemo(() => (entries ? navigable(entries) : []), [entries]);
  const selected = useMemo(() => {
    if (!entries || !selectedId) return null;
    const direct = order.find((e) => e.ir_id === selectedId);
    if (direct) return direct;
    // An id of the IR that is not a step (an expression): show the instruction holding it.
    const byId = new Map(entries.map((e) => [e.ir_id, e]));
    let current = byId.get(selectedId) ?? null;
    while (current && !order.includes(current)) current = current.parent ? byId.get(current.parent) ?? null : null;
    return current;
  }, [entries, order, selectedId]);
  const [unmappedLine, setUnmappedLine] = useState<number | null>(null);
  const [fragmentId, setFragmentId] = useState<string | null>(null);
  const [reveal, setReveal] = useState<{ source: { line: number; key: number } | null; target: { line: number; key: number } | null }>({ source: null, target: null });

  const rel = useMemo(() => (selected && entries ? relations(selected, entries, order) : null), [selected, entries, order]);
  const fragment = rel?.fragments.find((f) => f.ir_id === fragmentId) ?? null;

  const choose = useCallback(
    (entry: MappingEntry | null) => {
      onSelect(entry?.ir_id ?? null);
      setFragmentId(null);
      setUnmappedLine(null);
      if (entry) markMilestone('comparison_seen');
    },
    [onSelect]
  );

  // Any new selection (click, step, IR explorer, diagnostic): bring both parts into view when hidden.
  useEffect(() => {
    if (selected) {
      const key = Date.now();
      setReveal({ source: selected.source ? { line: selected.source.start.line, key } : null, target: selected.targets[0] ? { line: selected.targets[0].start_line, key } : null });
    }
    // Only when the selection changes from outside.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const sourceHighlights = useMemo<CodeHighlight[]>(() => {
    const marks: CodeHighlight[] = [];
    if (selected?.source) marks.push({ startLine: selected.source.start.line, endLine: selected.source.end.line, tone: 'main' });
    if (fragment?.source) {
      marks.push({
        startLine: fragment.source.start.line,
        endLine: fragment.source.end.line,
        startColumn: fragment.source.start.line === fragment.source.end.line ? fragment.source.start.column : undefined,
        endColumn: fragment.source.start.line === fragment.source.end.line ? fragment.source.end.column : undefined,
        tone: 'fragment',
      });
    }
    return marks;
  }, [selected, fragment]);

  const targetHighlights = useMemo<CodeHighlight[]>(() => {
    const marks: CodeHighlight[] = [];
    if (selected) {
      for (const t of selected.targets) {
        marks.push({ startLine: t.start_line, endLine: t.end_line, startColumn: t.start_column, endColumn: t.end_column, tone: selected.state === 'partial' ? 'related' : 'main' });
      }
    }
    if (fragment) {
      for (const t of fragment.targets) marks.push({ startLine: t.start_line, endLine: t.end_line, startColumn: t.start_column, endColumn: t.end_column, tone: 'fragment' });
    }
    return marks;
  }, [selected, fragment]);

  const understanding = useMemo(
    () =>
      selected && translated
        ? understandTransformation({
            entry: selected,
            fragments: rel?.fragments ?? [],
            sourceCode: request.content,
            targetCode: translated,
            sourceLanguage: request.source_language,
            targetLanguage: request.target_language,
            diagnostics: outcome.diagnostics,
            validation: outcome.validation,
          })
        : null,
    [selected, rel, translated, request, outcome]
  );

  const located = outcome.diagnostics.filter((d) => d.location);
  const position = selected ? order.indexOf(selected) + 1 : 0;

  // States without correspondences: say which one, keep the two codes visible.
  let banner: { title: string; text: string; tone: 'info' | 'unavailable' | 'pending' } | null = null;
  if (!translated) {
    banner =
      outcome.status === 'blocked' || outcome.status === 'error'
        ? { title: STATE_LABEL.error, text: 'Le moteur n’a pas produit de code cible : il n’y a pas de correspondance à montrer. Les diagnostics ci-dessous disent pourquoi.', tone: 'unavailable' }
        : { title: STATE_LABEL.not_translated, text: 'Traduisez d’abord le code : les correspondances se rapportent au code cible produit.', tone: 'info' };
  } else if (loading) {
    banner = { title: 'Calcul des correspondances…', text: 'Le moteur suit son générateur sur ce code.', tone: 'pending' };
  } else if (error) {
    banner = { title: 'Correspondance précise non disponible', text: error, tone: 'unavailable' };
  } else if (mapping && !entries) {
    const u = usableMapping(mapping, translated);
    banner = { title: 'Correspondance précise non disponible', text: u.ok ? '' : u.reason, tone: 'unavailable' };
  }

  return (
    <div className="space-y-3">
      {banner && (
        <NoticeBanner tone={banner.tone} title={banner.title}>
          {banner.text}
        </NoticeBanner>
      )}

      {entries && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={`${SECONDARY} px-2.5`} onClick={() => choose(neighbour(order, selected?.ir_id ?? null, -1))} disabled={!order.length} aria-label="Élément précédent">
            <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            Précédent
          </button>
          <button type="button" className={`${SECONDARY} px-2.5`} onClick={() => choose(neighbour(order, selected?.ir_id ?? null, 1))} disabled={!order.length} aria-label="Élément suivant" data-demo-id="element-suivant">
            Suivant
            <ChevronRight className="h-4 w-4" aria-hidden="true" />
          </button>
          <button type="button" className={`${SECONDARY} px-2.5`} onClick={() => choose(null)} disabled={!selected} aria-label="Réinitialiser la sélection">
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            Réinitialiser
          </button>
          <span className="text-xs text-muted" aria-live="polite">
            {selected ? `${position} / ${order.length} · ${entryTitle(selected)}` : `${order.length} éléments reliés · cliquez dans un des deux codes`}
          </span>
          {mapping && (
            <span className="ml-auto flex flex-wrap gap-1.5 text-[11px]">
              <Badge tone="success">{mapping.summary.exact} exactes</Badge>
              {mapping.summary.multiple > 0 && <Badge tone="transform">{mapping.summary.multiple} multiples</Badge>}
              {mapping.summary.partial > 0 && <Badge tone="warn">{mapping.summary.partial} partielles</Badge>}
              {mapping.summary.unavailable > 0 && <Badge tone="muted">{mapping.summary.unavailable} sans correspondance</Badge>}
            </span>
          )}
        </div>
      )}

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="overflow-hidden rounded-xl border border-line">
          <div className="flex items-center justify-between gap-2 border-b border-line bg-raised px-3 py-1.5 text-xs">
            <span className="font-semibold text-ink">Source · {languageName(request.source_language)}</span>
            {selected && <span className="text-muted">{sourceLabel(selected)}</span>}
          </div>
          <CodeSurface
            ariaLabel="Code source traduit (lecture seule)"
            value={request.content}
            language={languageStyle(request.source_language).monaco}
            isDark={isDark}
            readOnly
            height="340px"
            highlights={sourceHighlights}
            reveal={reveal.source}
            onCursor={(line, column) => {
              if (!entries) return;
              const hit = entryAt(order, line, column);
              if (hit) choose(hit);
              else {
                onSelect(null);
                setUnmappedLine(line);
              }
            }}
          />
        </div>
        <div className="overflow-hidden rounded-xl border border-line">
          <div className="flex items-center justify-between gap-2 border-b border-line bg-raised px-3 py-1.5 text-xs">
            <span className="font-semibold text-ink">Cible · {languageName(request.target_language)}</span>
            {selected && <span className="text-muted">{targetLabel(selected)}</span>}
          </div>
          {translated ? (
            <CodeSurface
              ariaLabel="Code cible produit (lecture seule)"
              value={translated}
              language={languageStyle(request.target_language).monaco}
              isDark={isDark}
              readOnly
              height="340px"
              highlights={targetHighlights}
              reveal={reveal.target}
              onCursor={(line) => {
                if (!entries) return;
                const hit = entriesAtTarget(order, line)[0] ?? null;
                if (hit) choose(hit);
                else {
                  onSelect(null);
                  setUnmappedLine(null);
                }
              }}
            />
          ) : (
            <p className="p-6 text-center text-xs text-muted">Pas de code cible.</p>
          )}
        </div>
      </div>

      {entries && !selected && unmappedLine !== null && (
        <NoticeBanner tone="info" title="Correspondance précise non disponible">
          Ligne {unmappedLine} du source : {STATE_HELP.none}
        </NoticeBanner>
      )}

      {selected && understanding && (
        <section data-demo-id="explication-transformation" aria-label="Explication de la transformation" className="space-y-3 rounded-xl border border-violet-400/40 bg-violet-500/5 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-ink">{entryTitle(selected)}</h3>
              <Badge tone={STATE_TONE[selected.state]}>{STATE_LABEL[selected.state]}</Badge>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => onShowInIr(selected.ir_id)} className="inline-flex items-center gap-1 rounded-lg border border-line px-2 py-0.5 text-[11px] font-medium text-accent hover:bg-raised">
                <Waypoints className="h-3 w-3" aria-hidden="true" />
                Voir dans l’IR
              </button>
              <UnderstandButton label="Ouvrir à côté" build={() => understanding} />
            </div>
          </div>
          <UnderstandingBody understanding={understanding} />
          {rel && (rel.parent || rel.children.length > 0 || rel.fragments.length > 0) && (
            <div className="space-y-2 border-t border-line pt-3 text-xs">
              <p className="font-semibold text-muted">Éléments associés</p>
              <div className="flex flex-wrap gap-1.5">
                {rel.parent && (
                  <button type="button" onClick={() => choose(rel.parent)} className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2 py-1 text-ink hover:border-violet-400">
                    <ArrowUp className="h-3 w-3" aria-hidden="true" />
                    {entryTitle(rel.parent)} · {sourceLabel(rel.parent)}
                  </button>
                )}
                {rel.children.slice(0, 20).map((child) => (
                  <button key={child.ir_id} type="button" onClick={() => choose(child)} className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2 py-1 text-ink hover:border-violet-400">
                    <ArrowDown className="h-3 w-3" aria-hidden="true" />
                    {entryTitle(child)} · {sourceLabel(child)}
                  </button>
                ))}
              </div>
              {rel.fragments.length > 0 && (
                <div className="flex flex-wrap gap-1.5" aria-label="Parties de l’élément">
                  {rel.fragments.slice(0, 24).map((f) => (
                    <button
                      key={f.ir_id}
                      type="button"
                      aria-pressed={fragmentId === f.ir_id}
                      onClick={() => setFragmentId(fragmentId === f.ir_id ? null : f.ir_id)}
                      className={`rounded-md border px-1.5 py-0.5 font-mono text-[11px] ${fragmentId === f.ir_id ? 'border-teal-500 bg-teal-500/15 text-ink' : 'border-line bg-surface text-muted hover:text-ink'}`}
                    >
                      {request.content.split('\n')[f.source!.start.line - 1]?.slice(f.source!.start.column - 1, f.source!.start.line === f.source!.end.line ? f.source!.end.column - 1 : undefined) || f.node_type}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {located.length > 0 && (
        <section aria-label="Diagnostics situés dans le code" className="space-y-2 rounded-xl border border-line p-3">
          <h3 className="text-xs font-semibold text-muted">Diagnostics du moteur ({located.length})</h3>
          <ul className="space-y-1.5 text-xs">
            {located.slice(0, 40).map((d, i) => {
              const target = entries ? entryForDiagnostic(order, d) : null;
              return (
                <li key={`${d.code}-${i}`} className="flex flex-wrap items-center gap-2">
                  <Badge tone={d.severity === 'error' || d.severity === 'fatal' ? 'danger' : d.severity === 'warning' ? 'warn' : 'muted'}>{SEVERITY_LABEL[d.severity]}</Badge>
                  <span className="font-mono text-muted">L{d.location!.start.line}</span>
                  <span className={ROW_MESSAGE}>{d.message}</span>
                  {target && (
                    <button type="button" onClick={() => choose(target)} className="rounded-lg border border-line px-2 py-0.5 text-[11px] text-accent hover:bg-raised">
                      Voir dans le code
                    </button>
                  )}
                  <UnderstandButton build={() => understandDiagnostic(d, request.source_language, request.target_language)} />
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {entries && order.length > 0 && (
        <details className="rounded-xl border border-line p-3 text-xs">
          <summary className="cursor-pointer font-medium text-muted hover:text-ink">Toutes les correspondances, en texte ({order.length})</summary>
          <div className="relative mt-2 overflow-x-auto">
            <table className="w-full text-left">
              <caption className="sr-only">Éléments du source et leur place dans le code cible</caption>
              <thead className="text-muted">
                <tr>
                  <th scope="col" className="py-1 pr-3 font-medium">Source</th>
                  <th scope="col" className="py-1 pr-3 font-medium">Élément</th>
                  <th scope="col" className="py-1 pr-3 font-medium">Correspondance</th>
                  <th scope="col" className="py-1 pr-3 font-medium">Cible</th>
                  <th scope="col" className="py-1 font-medium">Diagnostics</th>
                </tr>
              </thead>
              <tbody>
                {order.map((e) => (
                  <tr key={e.ir_id} className={`border-t border-line ${e === selected ? 'bg-violet-500/10' : ''}`}>
                    <td className="py-1 pr-3 font-mono">{sourceLabel(e)}</td>
                    <td className="py-1 pr-3">
                      <button type="button" onClick={() => choose(e)} className="text-left text-accent hover:underline">
                        {entryTitle(e)}
                      </button>
                    </td>
                    <td className="py-1 pr-3">{STATE_LABEL[e.state]}</td>
                    <td className="py-1 pr-3 font-mono">{targetLabel(e)}</td>
                    <td className="py-1">{diagnosticsOf(e, outcome.diagnostics).length || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {mapping && <p className="mt-2 text-muted">Méthode : {mapping.method}</p>}
        </details>
      )}
    </div>
  );
}
