import { Beaker, Code2, Compass, FolderKanban, MousePointer2, Network } from 'lucide-react';
import type { ReactNode } from 'react';
import type { NavSection, Navigate } from '../../types/api';
import { LandingSection, NavButton, Reveal, SectionHeading, usePublicSite } from './shared';

// Illustrations: drawn shapes, not screenshots, and hidden from screen readers (the text says it all).

function Bars({ widths, highlight, tone }: { widths: number[]; highlight: number[]; tone: 'violet' | 'teal' }) {
  const on = tone === 'violet' ? 'bg-violet-500/60' : 'bg-teal-500/60';
  return (
    <div className="space-y-2">
      {widths.map((w, i) => (
        <div key={i} className="flex items-center gap-2" style={{ paddingLeft: `${(i % 3) * 10}px` }}>
          <span className={`h-2 rounded-full transition-colors duration-500 ${highlight.includes(i) ? on : 'bg-line'}`} style={{ width: `${w}%` }} />
        </div>
      ))}
    </div>
  );
}

function TranslateArt() {
  return (
    <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3">
      {(['Source', 'Cible'] as const).map((label, side) => (
        <div key={label} className={`rounded-xl border border-line bg-surface p-3 shadow-sm ${side === 1 ? 'col-start-3' : ''}`}>
          <p className="mb-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted">{label}</p>
          <Bars widths={side === 0 ? [70, 52, 80, 44, 60] : [78, 58, 66, 84, 48]} highlight={side === 0 ? [1, 2] : [1, 2, 3]} tone="violet" />
        </div>
      ))}
      <span className="col-start-2 row-start-1 grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-md">
        <Code2 className="h-4 w-4" aria-hidden="true" />
      </span>
    </div>
  );
}

function UnderstandArt() {
  const children = ['condition', 'affectation', 'boucle', 'retour'];
  return (
    <div className="space-y-2 font-mono text-[11px]">
      <span className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/40 bg-violet-500/10 px-2 py-1 font-semibold text-transform">
        <Network className="h-3 w-3" aria-hidden="true" />
        fonction moyenne
      </span>
      <ul className="ml-3 space-y-1.5 border-l-2 border-violet-500/30 pl-3">
        {children.map((c, i) => (
          <li key={c} className="relative flex items-center gap-2 before:absolute before:-left-3 before:top-1/2 before:h-0.5 before:w-2.5 before:bg-violet-500/30">
            <span className={`rounded-md border px-1.5 py-0.5 ${i === 2 ? 'border-teal-500/50 bg-teal-500/10 text-success' : 'border-line bg-surface text-ink'}`}>{c}</span>
            {i === 2 && <span className="text-muted">↔ for (const n of notes)</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ExperimentArt() {
  return (
    <div className="space-y-2.5">
      <div className="rounded-xl border border-line bg-surface p-3 font-mono text-[11px] text-ink shadow-sm">
        <span className="ct-tok-keyword">for</span> n <span className="ct-tok-keyword">in</span> notes:
        <br />
        <span className="ml-4 rounded bg-indigo-500/15 px-0.5">total += n</span>
        <span className="ml-0.5 inline-block h-3.5 w-px translate-y-0.5 bg-accent" />
      </div>
      <div className="flex items-center gap-2 text-[11px] text-muted">
        <MousePointer2 className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
        Vous modifiez, le moteur retraduit.
      </div>
      <div className="rounded-xl border border-teal-500/40 bg-teal-500/5 p-3">
        <Bars widths={[64, 48]} highlight={[1]} tone="teal" />
      </div>
    </div>
  );
}

function ExploreArt() {
  const nodes = [
    { id: 'main', x: 40, y: 60, label: 'main' },
    { id: 'calc', x: 150, y: 24, label: 'calcul' },
    { id: 'model', x: 150, y: 96, label: 'modèles' },
    { id: 'util', x: 260, y: 60, label: 'outils' },
  ];
  const at = (id: string) => nodes.find((n) => n.id === id)!;
  const links: Array<[string, string]> = [
    ['main', 'calc'],
    ['main', 'model'],
    ['calc', 'util'],
    ['model', 'util'],
  ];
  return (
    <svg viewBox="0 0 300 120" className="mx-auto h-auto w-full max-w-sm" aria-hidden="true">
      {links.map(([a, b]) => (
        <line key={a + b} x1={at(a).x} y1={at(a).y} x2={at(b).x} y2={at(b).y} className="stroke-indigo-500/40" strokeWidth="2" />
      ))}
      <line x1={260} y1={60} x2={290} y2={108} className="stroke-amber-500/60" strokeWidth="2" strokeDasharray="4 4" />
      {nodes.map((n) => (
        <g key={n.id}>
          <rect x={n.x - 30} y={n.y - 13} width="60" height="26" rx="8" className="fill-[var(--ct-surface)]" />
          <rect x={n.x - 30} y={n.y - 13} width="60" height="26" rx="8" className={n.id === 'main' ? 'fill-indigo-500/15 stroke-indigo-500/60' : 'fill-[var(--ct-surface)] stroke-[var(--ct-line)]'} strokeWidth="1.5" />
          <text x={n.x} y={n.y + 4} textAnchor="middle" className="fill-[var(--ct-ink)] font-mono text-[11px]">
            {n.label}
          </text>
        </g>
      ))}
      <circle cx="290" cy="108" r="5" className="fill-amber-500/70" />
    </svg>
  );
}

interface Experience {
  id: string;
  eyebrow: string;
  icon: typeof Code2;
  title: string;
  text: string;
  art: ReactNode;
  to: NavSection;
  action: string;
  span: string;
  tone: string;
}

const EXPERIENCES: Experience[] = [
  {
    id: 'traduire',
    eyebrow: 'Traduire',
    icon: Code2,
    title: 'Changez de langage, pas d’intention.',
    text: 'Transformez un fichier ou un projet vers un autre langage lorsque le moteur prend en charge la construction concernée.',
    art: <TranslateArt />,
    to: 'translate',
    action: 'Ouvrir la traduction',
    span: 'xl:col-span-4',
    tone: 'from-indigo-500/10',
  },
  {
    id: 'comprendre',
    eyebrow: 'Comprendre',
    icon: Compass,
    title: 'Chaque transformation a une explication.',
    text: 'Explorez les correspondances, les diagnostics et la représentation intermédiaire pour comprendre ce qui change.',
    art: <UnderstandArt />,
    to: 'learn',
    action: 'Ouvrir la découverte',
    span: 'xl:col-span-2',
    tone: 'from-violet-500/10',
  },
  {
    id: 'experimenter',
    eyebrow: 'Expérimenter',
    icon: Beaker,
    title: 'Apprenez en manipulant.',
    text: 'Modifiez de petits exemples et observez le résultat produit par le véritable moteur.',
    art: <ExperimentArt />,
    to: 'lab',
    action: 'Ouvrir le laboratoire',
    span: 'xl:col-span-2',
    tone: 'from-teal-500/10',
  },
  {
    id: 'explorer',
    eyebrow: 'Explorer',
    icon: FolderKanban,
    title: 'Découvrez l’intérieur de vos projets.',
    text: 'Visualisez les fichiers, les dépendances et les relations connues dans un projet.',
    art: <ExploreArt />,
    to: 'projects',
    action: 'Ouvrir les projets',
    span: 'xl:col-span-4',
    tone: 'from-amber-500/10',
  },
];

export function Experiences({ onNavigate }: { onNavigate: Navigate }) {
  const site = usePublicSite();
  return (
    <LandingSection id="experiences" labelledBy="experiences-title" className="space-y-10">
      <SectionHeading
        id="experiences-title"
        eyebrow="Quatre expériences"
        title="Traduire n’est que le début."
        lead={`Le même moteur sert à traduire, à expliquer, à expérimenter et à explorer. Chaque porte ouvre un espace de l’application${site ? ', une fois installée sur votre machine' : ''}.`}
      />
      <ul className="grid gap-5 md:grid-cols-2 xl:grid-cols-6">
        {EXPERIENCES.map((xp) => {
          const Icon = xp.icon;
          return (
            <Reveal as="li" key={xp.id} className={xp.span}>
              <article
                aria-labelledby={`xp-${xp.id}`}
                className="group flex h-full flex-col gap-6 overflow-hidden rounded-3xl border border-line bg-surface p-6 transition duration-300 hover:-translate-y-1 hover:border-indigo-400/60 hover:shadow-xl hover:shadow-indigo-950/5 motion-reduce:hover:translate-y-0 sm:p-7"
              >
                <div aria-hidden="true" className={`rounded-2xl bg-gradient-to-br ${xp.tone} to-transparent p-5 ring-1 ring-line`}>
                  {xp.art}
                </div>
                <div className="flex flex-1 flex-col gap-3">
                  <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-transform">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                    {xp.eyebrow}
                  </p>
                  <h3 id={`xp-${xp.id}`} className="text-xl font-semibold tracking-tight text-ink [text-wrap:balance]">
                    {xp.title}
                  </h3>
                  <p className="text-sm leading-relaxed text-muted">{xp.text}</p>
                  {!site && (
                    <div className="mt-auto pt-2">
                      <NavButton to={xp.to} onNavigate={onNavigate} variant="ghost" className="-ml-3">
                        {xp.action}
                      </NavButton>
                    </div>
                  )}
                </div>
              </article>
            </Reveal>
          );
        })}
      </ul>
    </LandingSection>
  );
}
