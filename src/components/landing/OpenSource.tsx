import { useState } from 'react';
import { BookOpen, Check, CircleSlash, Copy, Cpu, Database, FlaskConical, Github, Package, Scale, Sparkles, Terminal } from 'lucide-react';
import { FAQ, INSTALL, LINKS, type PlatformStatus } from '../../lib/landing';
import logoUrl from '../../assets/logo.svg';
import { INSTALL_SECTION, LandingSection, SectionHeading, usePublicSite } from './shared';

const PLATFORM_LABEL: Record<PlatformStatus, { label: string; icon: typeof Check; className: string }> = {
  tried: { label: 'Essayé', icon: Check, className: 'bg-emerald-400/20 text-emerald-50 ring-emerald-300/40' },
  untried: { label: 'Non essayé', icon: FlaskConical, className: 'bg-amber-400/20 text-amber-50 ring-amber-300/40' },
  unsupported: { label: 'Pas encore', icon: CircleSlash, className: 'bg-indigo-950/40 text-indigo-100 ring-white/20' },
};

/** Installation with curl: the command, how to read the script first, and where it was tried. */
export function InstallCommand() {
  const [copied, setCopied] = useState<'idle' | 'done' | 'failed'>('idle');
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(INSTALL.command);
      setCopied('done');
    } catch {
      setCopied('failed');
    }
  };
  return (
    <div id={INSTALL_SECTION} className="relative mt-10 scroll-mt-24 rounded-2xl border border-white/20 bg-indigo-950/30 p-5 sm:p-6">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-4">
          <h3 tabIndex={-1} data-section-title className="flex items-center gap-2 text-lg font-semibold outline-none">
            <Terminal className="h-5 w-5" aria-hidden="true" />
            Installation en une commande
          </h3>
          <p className="text-sm leading-relaxed text-indigo-50">
            Sans droits d’administrateur : le script télécharge les sources de la dernière version publiée, installe les dépendances npm aux
            versions exactes du dépôt, construit l’interface et ajoute la commande <code className="font-mono">codetranslator</code>. Il demande{' '}
            {INSTALL.requirements}
          </p>
          <div className="flex items-start gap-2">
            <pre className="min-w-0 flex-1 whitespace-pre-wrap break-all rounded-xl bg-indigo-950/60 px-4 py-3 font-mono text-[13px] leading-relaxed text-indigo-50">
              <code>{INSTALL.command}</code>
            </pre>
            <button
              type="button"
              onClick={copy}
              aria-label="Copier la commande d’installation"
              className="inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white px-3 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-50"
            >
              {copied === 'done' ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
              <span className="hidden sm:inline">{copied === 'done' ? 'Copié' : 'Copier'}</span>
            </button>
          </div>
          <p role="status" className="-mt-2 text-xs text-indigo-100">
            {copied === 'done' ? 'Commande copiée.' : copied === 'failed' ? 'Copie impossible : sélectionnez la commande à la main.' : ''}
          </p>
          <details className="group rounded-xl border border-white/15 px-4 py-3 text-sm">
            <summary className="cursor-pointer font-semibold">Lire le script avant de l’exécuter</summary>
            <pre className="mt-3 whitespace-pre-wrap break-all rounded-lg bg-indigo-950/60 px-3 py-2 font-mono text-[13px] leading-relaxed text-indigo-50">
              <code>{INSTALL.readFirst.join('\n')}</code>
            </pre>
            <p className="mt-2 text-xs text-indigo-100">
              Ou sur GitHub :{' '}
              <a href={LINKS.installScript} target="_blank" rel="noopener noreferrer" className="font-semibold underline underline-offset-2 hover:text-white">
                install.sh
                <span className="sr-only"> (nouvel onglet)</span>
              </a>
              .
            </p>
          </details>
        </div>
        <div className="space-y-3">
          <h4 className="text-sm font-semibold uppercase tracking-[0.12em] text-indigo-100">Systèmes</h4>
          <ul className="space-y-3">
            {INSTALL.platforms.map((p) => {
              const { label, icon: Icon, className } = PLATFORM_LABEL[p.status];
              return (
                <li key={p.id} className="rounded-xl border border-white/15 p-4">
                  <p className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">{p.name}</span>
                    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${className}`}>
                      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      {label}
                    </span>
                  </p>
                  <p className="mt-1.5 text-sm leading-relaxed text-indigo-50">{p.note}</p>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
    </div>
  );
}

const FACTS = [
  { icon: Scale, title: 'Open source, licence MIT', text: 'Le code se lit, se modifie et se redistribue librement.' },
  { icon: Cpu, title: 'Fonctionnement local', text: 'Le serveur n’écoute que sur cet ordinateur ; le moteur n’appelle aucun service distant.' },
  { icon: Database, title: 'Données locales', text: 'Projets, réglages et historiques vivent dans une base SQLite sur votre machine.' },
  { icon: Sparkles, title: 'IA facultative', text: 'Désactivée par défaut. Tout envoi à un service distant demande votre confirmation.' },
];

export function OpenSource() {
  return (
    <LandingSection
      id="open-source"
      labelledBy="open-source-title"
      className="relative overflow-hidden rounded-[2rem] bg-gradient-to-br from-indigo-600 via-violet-600 to-indigo-700 px-5 py-12 text-white sm:px-10 lg:px-14"
    >
      <div aria-hidden="true" className="pointer-events-none absolute -right-20 -top-24 h-80 w-80 rounded-full bg-white/10 blur-3xl" />
      <div className="relative grid gap-10 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-center">
        <div className="space-y-6">
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-indigo-100">Open source et local-first</p>
          <h2 id="open-source-title" tabIndex={-1} data-section-title className="text-3xl font-semibold tracking-tight outline-none sm:text-4xl [text-wrap:balance]">
            Votre code reste à vous. Le nôtre est ouvert.
          </h2>
          <p className="max-w-xl text-base leading-relaxed text-indigo-50">
            CodeTranslator s’utilise dans votre navigateur, servi par un serveur local. Il est distribué en paquet Debian pour Linux amd64, et
            s’installe aussi depuis les sources avec une commande curl ; la sandbox d’exécution repose sur Bubblewrap, sous Linux x86-64.
          </p>
          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <a
              href={LINKS.repository}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-white px-4 py-2 text-sm font-semibold text-indigo-700 shadow-lg transition hover:bg-indigo-50"
            >
              <Github className="h-4 w-4" aria-hidden="true" />
              Voir le code source GitHub
              <span className="sr-only"> (nouvel onglet)</span>
            </a>
            <a
              href={LINKS.installation}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-white/40 px-4 py-2 text-sm font-semibold text-white transition hover:bg-white/10"
            >
              <Package className="h-4 w-4" aria-hidden="true" />
              Découvrir l’installation
              <span className="sr-only"> (nouvel onglet)</span>
            </a>
            <a
              href={LINKS.documentation}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-white/40 px-4 py-2 text-sm font-semibold text-white transition hover:bg-white/10"
            >
              <BookOpen className="h-4 w-4" aria-hidden="true" />
              Consulter la documentation
              <span className="sr-only"> (nouvel onglet)</span>
            </a>
          </div>
          <p className="text-xs text-indigo-100">
            Le paquet est aussi publié sur{' '}
            <a href={LINKS.releases} target="_blank" rel="noopener noreferrer" className="font-semibold underline underline-offset-2 hover:text-white">
              la page des préversions swinux-Linux
              <span className="sr-only"> (nouvel onglet)</span>
            </a>
            .
          </p>
        </div>
        <ul className="grid gap-3 sm:grid-cols-2">
          {FACTS.map(({ icon: Icon, title, text }) => (
            <li key={title} className="rounded-2xl border border-white/20 bg-white/10 p-5 backdrop-blur">
              <Icon className="h-5 w-5 text-white" aria-hidden="true" />
              <h3 className="mt-3 text-sm font-semibold">{title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-indigo-50">{text}</p>
            </li>
          ))}
        </ul>
      </div>
      <InstallCommand />
    </LandingSection>
  );
}

export function Faq() {
  return (
    <LandingSection id="faq" labelledBy="faq-title" className="grid gap-10 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
      <SectionHeading id="faq-title" eyebrow="FAQ" title="Questions fréquentes" lead="Des réponses courtes, fidèles à l’état actuel du projet." />
      <div className="space-y-3">
        {FAQ.map((item) => (
          <details key={item.id} name="faq" className="group rounded-2xl border border-line bg-surface transition-colors open:border-indigo-400/60">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-2xl px-5 py-4 text-left text-sm font-semibold text-ink hover:bg-raised/60 sm:text-base [&::-webkit-details-marker]:hidden">
              {item.question}
              <span
                aria-hidden="true"
                className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-raised text-lg leading-none text-accent transition-transform group-open:rotate-45"
              >
                +
              </span>
            </summary>
            <p className="px-5 pb-5 text-sm leading-relaxed text-muted">{item.answer}</p>
          </details>
        ))}
      </div>
    </LandingSection>
  );
}

export function LandingFooter({ version }: { version: { number: string; date: string | null } | null }) {
  const site = usePublicSite();
  const links = [
    { href: LINKS.repository, label: 'GitHub' },
    { href: LINKS.documentation, label: 'Documentation' },
    { href: LINKS.installation, label: 'Installation' },
    { href: LINKS.license, label: 'Licence MIT' },
  ];
  return (
    <footer className="rounded-[2rem] border border-line bg-surface px-5 py-10 sm:px-10">
      <div className="flex flex-col gap-8 md:flex-row md:items-start md:justify-between">
        <div className="space-y-3">
          <p className="flex items-center gap-2.5">
            <img src={logoUrl} alt="" width={36} height={36} className="h-9 w-9 rounded-xl shadow-sm" />
            <span className="text-lg font-semibold tracking-tight text-ink">CodeTranslator</span>
          </p>
          <p className="text-sm text-muted">Traduisez. Explorez. Comprenez.</p>
          <p className="text-xs text-muted">
            {version ? (
              <>
                {site ? 'Dernière préversion' : 'Version'} {version.number}
                {version.date ? ` · sortie le ${version.date}` : ''}
              </>
            ) : (
              'Version indisponible : le serveur local ne l’a pas indiquée.'
            )}
          </p>
        </div>
        <nav aria-label="Liens du projet">
          <ul className="flex flex-wrap gap-x-6 gap-y-3 text-sm">
            {links.map((l) => (
              <li key={l.label}>
                <a href={l.href} target="_blank" rel="noopener noreferrer" className="font-medium text-muted transition-colors hover:text-accent">
                  {l.label}
                  <span className="sr-only"> (nouvel onglet)</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
      </div>
      <p className="mt-8 border-t border-line pt-6 text-xs text-muted">
        Le code n’est pas seulement quelque chose que l’on écrit. C’est quelque chose que l’on peut comprendre.
      </p>
    </footer>
  );
}

