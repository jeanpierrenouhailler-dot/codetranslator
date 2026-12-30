import { useEffect, useState } from 'react';
import { Github, Moon, Sun } from 'lucide-react';
import logoUrl from '../assets/logo.svg';
import { Landing } from '../components/landing/Landing';
import { goToSection, INSTALL_SECTION, PublicSite as PublicSiteMode } from '../components/landing/shared';
import { LINKS } from '../lib/landing';
import { applyLanguagePalette } from '../lib/languages';
import { frenchDay } from '../lib/updates';
import type { CompatibilityEntry } from '../types/api';
import snapshot from './snapshot.json';

/**
 * The public site of CodeTranslator (site.html, npm run build:site): the home page of the application, with no local
 * server behind it. The directions come from src/site/snapshot.json (scripts/site_snapshot.py reads them from the
 * engine, and the tests check it is still what the engine says); the actions lead to the installation.
 */
const ENGINE = { matrix: snapshot.matrix as CompatibilityEntry[], languages: snapshot.languages, irVersion: snapshot.ir_schema_version };
const VERSION = { number: snapshot.release.version, date: frenchDay(snapshot.release.released_on) };
const SNAPSHOT = { engineVersion: snapshot.engine_version, release: snapshot.release.version };

function systemDark(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-color-scheme: dark)').matches;
}

export function PublicSite() {
  // A visitor's choice is kept; without one the site follows the system.
  const [dark, setDark] = useState<boolean>(() => {
    const saved = typeof window === 'undefined' ? null : window.localStorage.getItem('ct-theme');
    return saved === 'dark' || (saved !== 'light' && systemDark());
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
    applyLanguagePalette(dark);
  }, [dark]);

  const toggle = () => {
    const next = !dark;
    window.localStorage.setItem('ct-theme', next ? 'dark' : 'light');
    setDark(next);
  };

  return (
    <PublicSiteMode.Provider value={true}>
      <div className="min-h-screen bg-canvas text-ink">
        <a
          href="#contenu"
          className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2 focus:text-sm"
        >
          Aller au contenu
        </a>
        <header className="sticky top-0 z-20 border-b border-line bg-surface/90 backdrop-blur">
          <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
            <a href="#contenu" className="flex min-w-0 items-center gap-2.5 rounded-lg">
              <img src={logoUrl} alt="" width={32} height={32} className="h-8 w-8 shrink-0 rounded-xl shadow-sm" />
              <span className="truncate text-base font-semibold tracking-tight text-ink">CodeTranslator</span>
            </a>
            <nav aria-label="Site" className="flex shrink-0 items-center gap-2">
              <a
                href={LINKS.repository}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 rounded-xl px-3 py-1.5 text-sm font-medium text-muted transition-colors hover:bg-raised hover:text-ink"
              >
                <Github className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">GitHub</span>
                <span className="sr-only"> (nouvel onglet)</span>
              </a>
              <button
                type="button"
                data-nav="install"
                onClick={() => goToSection(INSTALL_SECTION)}
                className="hidden rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-3.5 py-1.5 text-sm font-semibold text-white shadow-sm transition hover:from-indigo-500 hover:to-violet-500 sm:inline-flex"
              >
                Installer
              </button>
              <button
                type="button"
                onClick={toggle}
                aria-label={dark ? 'Activer le mode clair' : 'Activer le mode sombre'}
                className="inline-flex items-center gap-2 whitespace-nowrap rounded-xl border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-raised"
              >
                {dark ? <Sun className="h-3.5 w-3.5" aria-hidden="true" /> : <Moon className="h-3.5 w-3.5" aria-hidden="true" />}
                <span className="hidden min-[380px]:inline">{dark ? 'Clair' : 'Sombre'}</span>
              </button>
            </nav>
          </div>
        </header>
        <main id="contenu" tabIndex={-1} className="px-4 py-6 outline-none sm:px-6 lg:px-8 lg:py-8">
          <Landing engine={ENGINE} state="ready" onRetry={() => undefined} version={VERSION} onNavigate={() => goToSection(INSTALL_SECTION)} snapshot={SNAPSHOT} />
        </main>
      </div>
    </PublicSiteMode.Provider>
  );
}
