/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useEffect, useState } from 'react';
import {
  Activity,
  ArrowRightLeft,
  Beaker,
  Code2,
  Compass,
  FolderKanban,
  History,
  Home,
  LayoutDashboard,
  Menu,
  Moon,
  Settings,
  Sun,
  X,
} from 'lucide-react';
import type { NavSection, NavTarget, ThemeMode } from './types/api';
import { applyLanguagePalette } from './lib/languages';
import { HomeView } from './views/HomeView';
import { DashboardView } from './views/DashboardView';
import { TranslateView } from './views/TranslateView';
import { ProjectsView } from './views/ProjectsView';
import { HistoryView } from './views/HistoryView';
import { SettingsView } from './views/SettingsView';
import { EngineStatusView } from './views/EngineStatusView';
import { LearnView } from './views/LearnView';
import { LabView } from './views/LabView';
import { UnderstandProvider } from './components/Understand';
import { DiscoveryNote } from './components/DiscoveryNote';

const NAV_GROUPS: Array<{ label: string; items: Array<{ id: NavSection; label: string; icon: typeof Home }> }> = [
  {
    label: 'Atelier',
    items: [
      { id: 'home', label: 'Accueil', icon: Home },
      { id: 'translate', label: 'Traduire', icon: Code2 },
      { id: 'projects', label: 'Projets', icon: FolderKanban },
      { id: 'lab', label: 'Laboratoire', icon: Beaker },
      { id: 'learn', label: 'Découvrir', icon: Compass },
    ],
  },
  {
    label: 'Suivi',
    items: [
      { id: 'dashboard', label: 'Tableau de bord', icon: LayoutDashboard },
      { id: 'history', label: 'Historique', icon: History },
      { id: 'engine', label: 'État du moteur', icon: Activity },
      { id: 'settings', label: 'Paramètres', icon: Settings },
    ],
  },
];
const NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

function resolveDark(mode: ThemeMode): boolean {
  if (mode === 'dark') return true;
  if (mode === 'light') return false;
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function Brand({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="flex items-center gap-2.5 rounded-lg text-left">
      <span className="grid h-8 w-8 place-items-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm" aria-hidden="true">
        <ArrowRightLeft className="h-4 w-4" />
      </span>
      <span className="text-base font-semibold tracking-tight text-ink">CodeTranslator</span>
    </button>
  );
}

function NavList({ section, onNavigate, label }: { section: NavSection; onNavigate: (s: NavSection) => void; label: string }) {
  return (
    <nav aria-label={label} className="flex-1 space-y-5 overflow-y-auto p-3">
      {NAV_GROUPS.map((group) => (
        <div key={group.label} className="space-y-1">
          <p className="px-3 text-[11px] font-semibold uppercase tracking-wider text-muted">{group.label}</p>
          {group.items.map((item) => {
            const Icon = item.icon;
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                aria-current={active ? 'page' : undefined}
                className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium transition-colors whitespace-nowrap ${
                  active ? 'bg-indigo-500/10 text-accent' : 'text-muted hover:bg-raised hover:text-ink'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

export default function App() {
  const [section, setSection] = useState<NavSection>('home');
  const [translateTarget, setTranslateTarget] = useState<NavTarget | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [themeMode, setThemeMode] = useState<ThemeMode>(() => {
    const saved = window.localStorage.getItem('ct-theme');
    if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    return 'light';
  });
  const [isDark, setIsDark] = useState<boolean>(() => resolveDark(themeMode));

  useEffect(() => {
    const apply = () => {
      const dark = resolveDark(themeMode);
      setIsDark(dark);
      document.documentElement.classList.toggle('dark', dark);
      applyLanguagePalette(dark);
    };
    apply();
    window.localStorage.setItem('ct-theme', themeMode);
    if (themeMode !== 'system') return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = () => apply();
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }, [themeMode]);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileMenuOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mobileMenuOpen]);

  const activeItem = NAV_ITEMS.find((item) => item.id === section) ?? NAV_ITEMS[0];

  const handleNavigate = (next: NavSection, target?: NavTarget) => {
    if (next === 'translate') setTranslateTarget(target ?? null);
    setSection(next);
    setMobileMenuOpen(false);
    window.scrollTo({ top: 0 });
  };

  const renderView = () => {
    switch (section) {
      case 'home':
        return <HomeView onNavigate={handleNavigate} />;
      case 'dashboard':
        return <DashboardView onNavigate={handleNavigate} />;
      case 'translate':
        return <TranslateView key={JSON.stringify(translateTarget)} isDark={isDark} initial={translateTarget} />;
      case 'projects':
        return <ProjectsView onSettings={() => handleNavigate('settings')} />;
      case 'history':
        return <HistoryView onNavigate={handleNavigate} />;
      case 'learn':
        return <LearnView onNavigate={handleNavigate} />;
      case 'lab':
        return <LabView isDark={isDark} />;
      case 'settings':
        return <SettingsView themeMode={themeMode} onThemeChange={setThemeMode} />;
      case 'engine':
        return <EngineStatusView />;
    }
  };

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2 focus:text-sm"
      >
        Aller au contenu
      </a>

      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-surface lg:flex">
        <div className="flex h-16 items-center px-5">
          <Brand onClick={() => handleNavigate('home')} />
        </div>
        <NavList section={section} onNavigate={handleNavigate} label="Navigation principale" />
        <div className="border-t border-line px-5 py-3 text-xs leading-relaxed text-muted">
          Moteur local et déterministe.
          <br />
          L’IA reste facultative.
        </div>
      </aside>

      {/* Mobile drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="fixed inset-0 bg-slate-950/50" onClick={() => setMobileMenuOpen(false)} aria-hidden="true" />
          <aside className="ct-rise relative z-50 flex w-64 max-w-[80vw] flex-col border-r border-line bg-surface">
            <div className="flex h-16 items-center justify-between px-4">
              <Brand onClick={() => handleNavigate('home')} />
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                aria-label="Fermer le menu"
                className="rounded-lg p-1.5 text-muted hover:bg-raised"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>
            <NavList section={section} onNavigate={handleNavigate} label="Navigation mobile" />
          </aside>
        </div>
      )}

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-line bg-surface/90 px-4 backdrop-blur lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Ouvrir le menu"
              className="rounded-lg p-2 text-muted hover:bg-raised lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <p className="truncate text-sm text-muted">
              <span className="hidden sm:inline">CodeTranslator</span>
              <span className="mx-2 hidden sm:inline" aria-hidden="true">/</span>
              <span className="font-medium text-ink">{activeItem.label}</span>
            </p>
          </div>

          <button
            type="button"
            onClick={() => setThemeMode(isDark ? 'light' : 'dark')}
            aria-label={isDark ? 'Activer le mode clair' : 'Activer le mode sombre'}
            className="inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-xl border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-raised"
          >
            {isDark ? <Sun className="h-3.5 w-3.5" aria-hidden="true" /> : <Moon className="h-3.5 w-3.5" aria-hidden="true" />}
            {isDark ? 'Clair' : 'Sombre'}
          </button>
        </header>

        <main id="contenu" tabIndex={-1} className="flex-1 px-4 py-6 outline-none sm:px-6 lg:px-8 lg:py-8">
          <UnderstandProvider>{renderView()}</UnderstandProvider>
          {section !== 'learn' && <DiscoveryNote onNavigate={handleNavigate} />}
        </main>
      </div>
    </div>
  );
}
