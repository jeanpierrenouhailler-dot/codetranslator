import { createContext, useContext, useEffect, useRef, useState, type ElementType, type ReactNode, type RefObject } from 'react';
import { ArrowRight } from 'lucide-react';
import type { NavSection, NavTarget, Navigate } from '../../types/api';

/**
 * The public site (site.html, npm run build:site) shows the same home page with no local server behind it: the
 * figures come from a snapshot of the engine, and the actions that would open a screen of the application lead to the
 * installation instead. False inside the application.
 */
export const PublicSite = createContext(false);
export const usePublicSite = () => useContext(PublicSite);

/** Where the public site sends its visitors: the installation block of the open source section. */
export const INSTALL_SECTION = 'installation';

export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

/** True once the element has entered the screen (at once without IntersectionObserver). */
export function useInView<T extends Element>(threshold = 0.15): [RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node || seen) return;
    if (typeof IntersectionObserver === 'undefined' || prefersReducedMotion()) {
      setSeen(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setSeen(true);
          observer.disconnect();
        }
      },
      { threshold, rootMargin: '0px 0px -8% 0px' },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [seen, threshold]);
  return [ref, seen];
}

/** A block that fades in once when it enters the screen. */
export function Reveal({ as: Tag = 'div', className = '', children, ...rest }: { as?: ElementType; className?: string; children: ReactNode } & Record<string, unknown>) {
  const [ref, seen] = useInView<HTMLElement>();
  return (
    <Tag ref={ref} className={`ct-reveal ${seen ? 'is-visible' : ''} ${className}`} {...rest}>
      {children}
    </Tag>
  );
}

/** Scrolls to a section of the page and moves the keyboard focus to its title. */
export function goToSection(id: string): void {
  const section = document.getElementById(id);
  if (!section) return;
  section.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
  const heading = section.querySelector<HTMLElement>('[data-section-title]');
  heading?.focus({ preventScroll: true });
}

/** Eyebrow, title and lead of a section. The title takes the focus when the page jumps to it. */
export function SectionHeading({
  id,
  eyebrow,
  title,
  lead,
  align = 'left',
}: {
  id: string;
  eyebrow?: string;
  title: string;
  lead?: ReactNode;
  align?: 'left' | 'center';
}) {
  return (
    <div className={`max-w-3xl space-y-3 ${align === 'center' ? 'mx-auto text-center' : ''}`}>
      {eyebrow && <p className="text-xs font-semibold uppercase tracking-[0.14em] text-transform">{eyebrow}</p>}
      <h2 id={id} tabIndex={-1} data-section-title className="text-3xl font-semibold tracking-tight text-ink outline-none sm:text-4xl [text-wrap:balance]">
        {title}
      </h2>
      {lead && <p className="text-base leading-relaxed text-muted [text-wrap:pretty]">{lead}</p>}
    </div>
  );
}

/** A section of the landing: anchored, spaced, titled by its heading. */
export function LandingSection({ id, labelledBy, className = '', children }: { id: string; labelledBy: string; className?: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={labelledBy} className={`scroll-mt-20 ${className}`}>
      {children}
    </section>
  );
}

const NAV_STYLE = {
  primary:
    'bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-lg shadow-indigo-600/20 hover:from-indigo-500 hover:to-violet-500 hover:shadow-indigo-600/30',
  secondary: 'border border-line bg-surface text-ink hover:border-indigo-400 hover:bg-raised',
  ghost: 'text-accent hover:bg-indigo-500/10',
};

/**
 * A button that opens a screen of the application. data-nav names that screen, so the tests can
 * check where every action of the page leads. On the public site there is no application to open: the button leads
 * to the installation with publicLabel (data-nav="install"), or is left out when it has none.
 */
export function NavButton({
  to,
  target,
  onNavigate,
  variant = 'secondary',
  size = 'md',
  className = '',
  publicLabel,
  children,
}: {
  to: NavSection;
  target?: NavTarget;
  onNavigate: Navigate;
  variant?: keyof typeof NAV_STYLE;
  size?: 'md' | 'lg';
  className?: string;
  publicLabel?: string;
  children: ReactNode;
}) {
  const site = usePublicSite();
  const sizing = size === 'lg' ? 'px-5 py-3 text-sm sm:text-base' : 'px-4 py-2 text-sm';
  if (site && !publicLabel) return null;
  return (
    <button
      type="button"
      data-nav={site ? 'install' : to}
      onClick={() => (site ? goToSection(INSTALL_SECTION) : onNavigate(to, target))}
      className={`group inline-flex min-h-11 items-center justify-center gap-2 whitespace-nowrap rounded-xl font-semibold transition ${sizing} ${NAV_STYLE[variant]} ${className}`}
    >
      {site ? publicLabel : children}
      <ArrowRight className="h-4 w-4 shrink-0 transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none" aria-hidden="true" />
    </button>
  );
}
