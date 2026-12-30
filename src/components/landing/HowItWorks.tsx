import { FileCode2, ScanSearch, ShieldCheck, Shuffle, Wand2 } from 'lucide-react';
import type { Navigate } from '../../types/api';
import { LandingSection, NavButton, SectionHeading, useInView, usePublicSite } from './shared';

/** The real chain of the engine (engine/, languages/<id>/, sandbox/), told simply. */
function steps(irVersion: string | null) {
  return [
    {
      icon: FileCode2,
      title: 'Votre code',
      text: 'Un fichier collé dans l’atelier, ou un projet entier importé.',
      detail: 'Dossier, archive ZIP, dépôt Git local ou dépôt GitHub public. Rien ne quitte la machine.',
      tone: 'text-accent bg-indigo-500/10 ring-indigo-500/25',
    },
    {
      icon: ScanSearch,
      title: 'Analyse du programme',
      text: 'Le connecteur du langage lit le programme et repère ce qu’il ne sait pas traduire.',
      detail: 'Chaque langage a son analyseur. Une construction hors du sous-ensemble pris en charge est signalée avant toute traduction.',
      tone: 'text-accent bg-indigo-500/10 ring-indigo-500/25',
    },
    {
      icon: Shuffle,
      title: 'Compréhension par l’IR',
      text: 'Le programme devient une représentation intermédiaire, commune à tous les langages.',
      detail: `Fonctions, types, boucles et appels y sont décrits sans syntaxe. L’IR est versionnée${irVersion ? ` (version ${irVersion})` : ''} et se consulte dans l’atelier.`,
      tone: 'text-transform bg-violet-500/10 ring-violet-500/25',
    },
    {
      icon: Wand2,
      title: 'Génération dans la cible',
      text: 'Le connecteur cible écrit le même programme dans l’autre langage.',
      detail: 'Quand les deux langages se comportent différemment, il ajoute le code qui garde le comportement de la source, et le signale.',
      tone: 'text-transform bg-violet-500/10 ring-violet-500/25',
    },
    {
      icon: ShieldCheck,
      title: 'Vérification du résultat',
      text: 'L’outil du langage cible contrôle le code produit.',
      detail: 'Compilateur ou vérificateur de la cible (tsc, javac, rustc…). Sur un projet, la sandbox exécute les deux versions et compare ce qu’elles produisent, sans conclure à l’équivalence.',
      tone: 'text-success bg-teal-500/10 ring-teal-500/25',
    },
  ];
}

export function HowItWorks({ irVersion, onNavigate }: { irVersion: string | null; onNavigate: Navigate }) {
  const site = usePublicSite();
  const [ref, seen] = useInView<HTMLOListElement>(0.2);
  const list = steps(irVersion);
  return (
    <LandingSection id="fonctionnement" labelledBy="fonctionnement-title" className="space-y-10">
      <SectionHeading
        id="fonctionnement-title"
        eyebrow="Comment ça marche"
        title="De votre code à sa nouvelle forme."
        lead="Cinq étapes, toujours les mêmes, pour chaque traduction. Aucune n’est cachée : l’atelier montre le résultat de chacune."
      />

      <div className="@container">
        <ol ref={ref} className={`ct-reveal grid gap-6 @min-[52rem]:grid-cols-5 @min-[52rem]:gap-4 ${seen ? 'is-visible' : ''}`}>
          {list.map((step, i) => {
            const Icon = step.icon;
            return (
              <li key={step.title} className="relative flex gap-4 @min-[52rem]:flex-col @min-[52rem]:gap-3">
                {i < list.length - 1 && (
                  <span
                    aria-hidden="true"
                    className="ct-step-link absolute left-6 top-14 h-[calc(100%-2rem)] w-0.5 rounded bg-gradient-to-b from-indigo-500/50 to-violet-500/50 @min-[52rem]:left-14 @min-[52rem]:top-6 @min-[52rem]:h-0.5 @min-[52rem]:w-[calc(100%-2.5rem)] @min-[52rem]:bg-gradient-to-r"
                    style={{ transitionDelay: `${200 + i * 160}ms` }}
                  />
                )}
                <span className={`relative z-10 grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-surface ring-1 ${step.tone}`}>
                  <Icon className="h-5 w-5" aria-hidden="true" />
                  <span className="absolute -right-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full bg-ink text-[10px] font-bold text-canvas">{i + 1}</span>
                </span>
                <div className="min-w-0 space-y-1.5 pb-2">
                  <h3 className="text-base font-semibold text-ink">{step.title}</h3>
                  <p className="text-sm leading-relaxed text-muted">{step.text}</p>
                  <details className="group text-xs text-muted">
                    <summary className="cursor-pointer list-none font-medium text-accent hover:underline [&::-webkit-details-marker]:hidden">
                      <span className="group-open:hidden">En savoir plus</span>
                      <span className="hidden group-open:inline">Moins de détails</span>
                    </summary>
                    <p className="mt-1.5 leading-relaxed">{step.detail}</p>
                  </details>
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      {!site && (
        <div className="flex flex-wrap items-center gap-3">
          <NavButton to="learn" onNavigate={onNavigate} variant="secondary">
            Suivre le parcours guidé
          </NavButton>
          <p className="text-sm text-muted">Un exemple pas à pas, avec ses refus expliqués.</p>
        </div>
      )}
    </LandingSection>
  );
}
