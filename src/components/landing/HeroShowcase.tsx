import { useEffect, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, ArrowRight, CheckCircle2, ChevronDown, Lightbulb, Sparkles } from 'lucide-react';
import {
  HERO_CORRESPONDENCES,
  HERO_EXAMPLE,
  codeLines,
  correspondenceAt,
  inRange,
  tokenize,
  type Correspondence,
} from '../../lib/landing';
import { languageColor, languageName } from '../../lib/languages';
import { prefersReducedMotion, useInView } from './shared';

const STEP_MS = 3600;

function CodeLine({ text, language }: { text: string; language: string }) {
  return (
    <>
      {tokenize(text, language).map((t, i) => (
        <span key={i} className={t.kind === 'plain' ? undefined : `ct-tok-${t.kind}`}>
          {t.text}
        </span>
      ))}
    </>
  );
}

/** One file of the example, its lines numbered, the current correspondence highlighted. */
function CodePanel({
  side,
  language,
  file,
  lines,
  active,
  onPick,
  footer,
}: {
  side: 'source' | 'target';
  language: string;
  file: string;
  lines: string[];
  active: Correspondence;
  onPick: (c: Correspondence) => void;
  footer?: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-xl shadow-indigo-950/5">
      <div className="flex items-center justify-between gap-2 border-b border-line bg-raised/60 px-4 py-2.5">
        <span className="flex min-w-0 items-center gap-2 text-xs font-semibold text-ink">
          <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: languageColor(language) }} />
          {languageName(language)}
          <span className="truncate font-mono font-normal text-muted">{file}</span>
        </span>
        <span className="shrink-0 rounded-full bg-surface px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-muted">
          {side === 'source' ? 'Source' : 'Cible'}
        </span>
      </div>
      <ol className="min-w-0 overflow-x-auto py-2 font-mono text-[12.5px] leading-6 sm:text-[13px] @min-[60rem]:text-[12px]" aria-label={`Code ${side === 'source' ? 'source' : 'cible'} en ${languageName(language)}`}>
        {lines.map((text, i) => {
          const n = i + 1;
          const main = inRange(n, active[side]);
          const added = side === 'target' && inRange(n, active.added);
          const owner = correspondenceAt(side, n);
          const tone = main
            ? 'bg-violet-500/12 border-transform'
            : added
              ? 'bg-teal-500/12 border-success'
              : 'border-transparent';
          return (
            // A click on a line is a shortcut for the mouse; the numbered buttons below do the same from the keyboard.
            <li key={n} onClick={owner ? () => onPick(owner) : undefined} className={`flex border-l-[3px] pr-4 transition-colors duration-300 ${owner ? 'cursor-pointer' : ''} ${tone}`}>
              <span aria-hidden="true" className="w-9 shrink-0 select-none pr-3 text-right text-muted/70">
                {n}
              </span>
              <span className="min-w-0 flex-1 whitespace-pre text-ink">
                <CodeLine text={text} language={language} />
              </span>
            </li>
          );
        })}
      </ol>
      {footer}
    </div>
  );
}

/**
 * The hero's illustration: a real translation of the engine, frozen in src/lib/landing.ts (and
 * checked again by the tests). It walks once through its correspondences, then waits for the visitor.
 */
export function HeroShowcase() {
  const [index, setIndex] = useState(0);
  const [touched, setTouched] = useState(false);
  const [full, setFull] = useState(false);
  const [ref, seen] = useInView<HTMLDivElement>(0.3);
  const timer = useRef<number | null>(null);
  const active = HERO_CORRESPONDENCES[index];
  const last = HERO_CORRESPONDENCES.length - 1;

  useEffect(() => {
    if (!seen || touched || index >= last || prefersReducedMotion()) return;
    timer.current = window.setTimeout(() => setIndex((i) => Math.min(i + 1, last)), STEP_MS);
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [seen, touched, index, last]);

  const pick = (c: Correspondence) => {
    setTouched(true);
    setIndex(HERO_CORRESPONDENCES.indexOf(c));
    if (c.added) setFull(true);
  };

  const source = codeLines(HERO_EXAMPLE.source.code);
  const target = codeLines(HERO_EXAMPLE.target.code);
  const shown = full ? target : target.slice(0, HERO_EXAMPLE.target.excerptLines);
  const hidden = target.length - HERO_EXAMPLE.target.excerptLines;

  return (
    <figure ref={ref} aria-labelledby="hero-example-caption" className="@container relative space-y-4">
      <div className="grid items-stretch gap-4 @min-[60rem]:grid-cols-[minmax(0,2fr)_auto_minmax(0,3fr)]">
        <CodePanel side="source" language={HERO_EXAMPLE.source.language} file={HERO_EXAMPLE.source.file} lines={source} active={active} onPick={pick} />

        <div className="flex items-center justify-center" aria-hidden="true">
          <div className="flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1.5 text-[11px] font-semibold text-transform shadow-sm @min-[60rem]:flex-col @min-[60rem]:rounded-2xl @min-[60rem]:px-2 @min-[60rem]:py-3">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>IR</span>
            <ArrowRight className="h-4 w-4 rotate-90 @min-[60rem]:rotate-0" aria-hidden="true" />
          </div>
        </div>

        <CodePanel
          side="target"
          language={HERO_EXAMPLE.target.language}
          file={HERO_EXAMPLE.target.file}
          lines={shown}
          active={active}
          onPick={pick}
          footer={
            <button
              type="button"
              onClick={() => setFull((v) => !v)}
              aria-expanded={full}
              className={`flex items-center justify-center gap-1.5 border-t px-4 py-2 text-xs font-medium transition-colors hover:bg-raised ${
                active.added && !full ? 'border-teal-500/40 bg-teal-500/10 text-success' : 'border-line text-accent'
              }`}
            >
              <ChevronDown className={`h-3.5 w-3.5 transition-transform ${full ? 'rotate-180' : ''}`} aria-hidden="true" />
              {full ? 'Masquer la fonction ajoutée' : `Voir le code complet (+ ${hidden} lignes ajoutées par le moteur)`}
            </button>
          }
        />
      </div>

      <div className="grid gap-3 @min-[40rem]:grid-cols-[minmax(0,1fr)_auto] @min-[40rem]:items-start">
        <div className="rounded-2xl border border-violet-500/30 bg-surface p-4 shadow-sm" aria-live="polite">
          <p className="flex items-center gap-2 text-sm font-semibold text-ink">
            <Lightbulb className="h-4 w-4 shrink-0 text-transform" aria-hidden="true" />
            <span>
              <span className="text-muted">{index + 1}/{HERO_CORRESPONDENCES.length} · </span>
              {active.title}
            </span>
          </p>
          <p className="mt-1.5 text-sm leading-relaxed text-muted">{active.text}</p>
          {active.added && (
            <p className="mt-2 flex items-start gap-1.5 text-xs text-warn">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Avertissement du moteur : {HERO_EXAMPLE.warning}
            </p>
          )}
        </div>
        <div role="group" aria-label="Correspondances de l’exemple" className="flex flex-wrap gap-1.5 @min-[40rem]:max-w-[16rem] @min-[40rem]:justify-end">
          {HERO_CORRESPONDENCES.map((c, i) => (
            <button
              key={c.id}
              type="button"
              onClick={() => pick(c)}
              aria-pressed={i === index}
              aria-label={`Correspondance ${i + 1} : ${c.title}`}
              className={`grid h-9 w-9 place-items-center rounded-xl border text-xs font-semibold transition ${
                i === index ? 'border-transform bg-violet-500/12 text-transform' : 'border-line bg-surface text-muted hover:border-violet-400 hover:text-ink'
              }`}
            >
              {i + 1}
            </button>
          ))}
        </div>
      </div>

      <figcaption id="hero-example-caption" className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5 font-medium text-success">
          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
          Accepté par {HERO_EXAMPLE.validator}
        </span>
        <span>
          Exemple pédagogique : sortie réelle du moteur {HERO_EXAMPLE.engineVersion} pour ce fichier, enregistrée dans la page et revérifiée par les
          tests du dépôt. Dans l’atelier, votre code est traduit en direct.
        </span>
      </figcaption>
    </figure>
  );
}
