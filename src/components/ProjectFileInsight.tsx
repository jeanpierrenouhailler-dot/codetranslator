import { useMemo } from 'react';
import { ArrowLeft, ArrowRight, CornerDownRight } from 'lucide-react';
import { FILE_STATUS } from '../lib/fileStatus';
import { impactOf, needsOf, rolesOf, translatedStatus } from '../lib/impact';
import { languageName } from '../lib/languages';
import { understandDiagnostic } from '../lib/understand';
import { SEVERITY_LABEL } from '../lib/explain';
import type { AnalyzedFile, DependencyGraphData, TranslatedFile } from '../types/project';
import { UnderstandButton } from './Understand';
import { Badge } from './ui';

const KIND_LABEL = { unresolved: 'introuvable', stdlib: 'bibliothèque standard', external: 'paquet externe', internal: 'projet' } as const;

function FileButton({ id, onSelect, note }: { id: string; onSelect: (id: string) => void; note?: string }) {
  return (
    <button type="button" onClick={() => onSelect(id)} className="inline-flex max-w-full items-center gap-1 rounded-md px-1 py-0.5 text-left font-mono text-ink hover:bg-raised hover:text-accent">
      <span className="break-all">{id}</span>
      {note && <span className="shrink-0 font-sans text-[10px] text-muted">{note}</span>}
    </button>
  );
}

/**
 * Everything the analysis knows about one file of the project: role, imports, importers, what may be
 * concerned by a change, symbols and diagnostics. Built from the overview only.
 */
export function ProjectFileInsight({
  graph,
  id,
  files,
  translated,
  languages,
  onSelect,
}: {
  graph: DependencyGraphData;
  id: string;
  files?: AnalyzedFile[];
  translated?: TranslatedFile[];
  languages?: { source: string; target: string };
  onSelect: (id: string) => void;
}) {
  const file = files?.find((f) => f.path === id);
  const roles = useMemo(() => rolesOf(graph, file, id), [graph, file, id]);
  const impact = useMemo(() => impactOf(graph, id), [graph, id]);
  const needs = useMemo(() => needsOf(graph, id), [graph, id]);
  const own = graph.edges.filter((e) => e.source === id && e.kind === 'internal');
  const result = translatedStatus(translated, id);
  const diagnostics = [...(file?.diagnostics ?? []), ...(result?.diagnostics ?? [])];

  return (
    <div className="space-y-3">
      <div>
        <p className="break-all font-mono text-sm font-semibold text-ink">{id}</p>
        <p className="mt-0.5 flex flex-wrap gap-1.5 text-[11px] text-muted">
          {file?.language && <Badge tone="muted">{languageName(file.language)}</Badge>}
          {file && <span>{file.lines} lignes</span>}
          {file && <span>analyse : {FILE_STATUS[file.status]?.label ?? file.status}</span>}
          {result && <span>traduction : {FILE_STATUS[result.status]?.label ?? result.status}{result.target_path ? ` → ${result.target_path}` : ''}</span>}
          {!file && <span>Fichier absent de l’analyse.</span>}
        </p>
      </div>

      {roles.length > 0 && (
        <div>
          <p className="font-semibold text-ink">Rôle dans le projet</p>
          <ul className="mt-1 space-y-0.5">
            {roles.map((r) => (
              <li key={r.label} className="text-muted">
                <span className="text-ink">{r.label}</span>
                {r.detail ? ` — ${r.detail}` : ''}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <p className="flex items-center gap-1 font-semibold text-ink">
          <ArrowRight className="h-3 w-3" aria-hidden="true" />
          Importe ({own.length + needs.external.length + needs.unresolved.length})
        </p>
        <ul className="mt-1 space-y-0.5">
          {own.map((e, i) => (
            <li key={`i-${i}`}>
              <FileButton id={e.target} onSelect={onSelect} note={`ligne ${e.line}${e.symbols.length ? ` · ${e.symbols.join(', ')}` : ''}`} />
            </li>
          ))}
          {[...needs.external, ...needs.unresolved].map((e, i) => (
            <li key={`x-${i}`} className={`break-all px-1 font-mono ${e.kind === 'unresolved' ? 'text-danger' : 'text-muted'}`}>
              {e.specifier} <span className="font-sans text-[10px]">({KIND_LABEL[e.kind]}, ligne {e.line})</span>
            </li>
          ))}
          {own.length + needs.external.length + needs.unresolved.length === 0 && <li className="text-muted">Rien.</li>}
        </ul>
        {needs.indirect.length > 0 && (
          <p className="mt-1 text-muted">
            Et, à travers eux : {needs.indirect.map((r) => r.id).join(', ')}.
          </p>
        )}
      </div>

      <div>
        <p className="flex items-center gap-1 font-semibold text-ink">
          <ArrowLeft className="h-3 w-3" aria-hidden="true" />
          Utilisé par ({impact.direct.length})
        </p>
        <ul className="mt-1 space-y-0.5">
          {impact.direct.map((d) => (
            <li key={d}>
              <FileButton id={d} onSelect={onSelect} />
            </li>
          ))}
          {impact.direct.length === 0 && <li className="text-muted">Aucun fichier du projet.</li>}
        </ul>
      </div>

      <div className="rounded-lg border border-line bg-raised/50 p-2">
        <p className="font-semibold text-ink">Si ce fichier change</p>
        <p className="mt-0.5 text-[11px] text-muted">
          Fichiers susceptibles d’être concernés, d’après les imports seulement. Ce n’est pas une mesure de l’effet sur le comportement.
        </p>
        <dl className="mt-1.5 space-y-1">
          <div>
            <dt className="text-muted">En dépendent directement ({impact.direct.length})</dt>
            <dd>{impact.direct.length ? impact.direct.map((d) => <FileButton key={d} id={d} onSelect={onSelect} />) : <span className="text-muted">aucune</span>}</dd>
          </div>
          <div>
            <dt className="text-muted">En dépendent indirectement ({impact.indirect.length})</dt>
            <dd>
              {impact.indirect.length ? (
                impact.indirect.map((r) => (
                  <span key={r.id} className="flex items-center gap-1">
                    <CornerDownRight className="h-3 w-3 shrink-0 text-muted" aria-hidden="true" />
                    <FileButton id={r.id} onSelect={onSelect} note={r.via ? `via ${r.via}` : undefined} />
                  </span>
                ))
              ) : (
                <span className="text-muted">aucune</span>
              )}
            </dd>
          </div>
          <div>
            <dt className="text-muted">Relation inconnue ({impact.unknown.length})</dt>
            <dd>
              {impact.unknown.length ? (
                <>
                  {impact.unknown.map((d) => <FileButton key={d} id={d} onSelect={onSelect} />)}
                  <p className="text-[11px] text-muted">Ces fichiers ont un import que le moteur n’a pas pu résoudre : on ne sait pas s’ils utilisent ce fichier.</p>
                </>
              ) : (
                <span className="text-muted">aucune</span>
              )}
            </dd>
          </div>
        </dl>
      </div>

      {file && file.symbols.length > 0 && (
        <div>
          <p className="font-semibold text-ink">Symboles définis ({file.symbols.length})</p>
          <ul className="mt-1 space-y-0.5 font-mono text-muted">
            {file.symbols.slice(0, 12).map((s) => (
              <li key={`${s.name}-${s.line}`} className="break-all">
                L{s.line} · {s.kind} {s.signature || s.name}
              </li>
            ))}
            {file.symbols.length > 12 && <li className="font-sans">… et {file.symbols.length - 12} autres</li>}
          </ul>
        </div>
      )}

      <div>
        <p className="font-semibold text-ink">Diagnostics ({diagnostics.length})</p>
        {diagnostics.length === 0 ? (
          <p className="mt-1 text-muted">Aucun pour ce fichier.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {diagnostics.slice(0, 15).map((d, i) => (
              <li key={`${d.code}-${i}`} className="flex flex-wrap items-center gap-1.5">
                <Badge tone={d.severity === 'error' || d.severity === 'fatal' ? 'danger' : d.severity === 'warning' ? 'warn' : 'muted'}>{SEVERITY_LABEL[d.severity]}</Badge>
                <span className="min-w-0 flex-1 break-words text-ink">{d.message}</span>
                {languages && <UnderstandButton build={() => understandDiagnostic(d, languages.source, languages.target)} />}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
