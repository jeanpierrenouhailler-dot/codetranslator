import { useRef, useState } from 'react';
import { Clock, ExternalLink, Play } from 'lucide-react';
import logoUrl from '../../assets/logo.svg';
import { LINKS, TUTORIAL, chapterTime, tutorialEmbedUrl } from '../../lib/landing';
import { LandingSection, SectionHeading } from './shared';

/**
 * The video tutorial. Until the visitor starts it, the player is a local poster: the page asks nothing of YouTube, so
 * the application stays local and works offline. A click (on the poster or on a chapter) puts the player of
 * youtube-nocookie.com in its place, started at that chapter.
 */
export function TutorialVideo() {
  const [start, setStart] = useState<number | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  const play = (at: number) => {
    setStart(at);
    frame.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };
  return (
    <LandingSection id="tutoriel" labelledBy="tutoriel-title" className="space-y-8">
      <SectionHeading
        id="tutoriel-title"
        eyebrow="Tutoriel vidéo"
        title="CodeTranslator en dix minutes."
        lead="Un tutoriel en français, pour débuter sans rien connaître de l’application : l’interface, une première traduction, sa vérification, puis la migration d’un projet entier. Tout y est filmé dans l’application réelle."
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <div className="space-y-2">
          <div ref={frame} className="@container relative aspect-video overflow-hidden rounded-3xl border border-line bg-surface shadow-xl shadow-indigo-950/10">
            {start === null ? (
              <button
                type="button"
                onClick={() => play(0)}
                className="group absolute inset-0 flex flex-col items-center justify-center gap-2 bg-gradient-to-br from-indigo-950 via-indigo-900 to-violet-900 p-4 text-white @min-[30rem]:gap-4 @min-[30rem]:p-6"
              >
                <span aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_30%_20%,rgba(165,243,252,0.2),transparent_55%)]" />
                <img src={logoUrl} alt="" className="relative hidden h-12 w-12 rounded-2xl shadow-lg @min-[30rem]:block @min-[48rem]:h-16 @min-[48rem]:w-16" />
                <span className="relative text-base font-semibold tracking-tight @min-[30rem]:text-lg @min-[48rem]:text-2xl">Tutoriel CodeTranslator</span>
                <span className="relative grid h-12 w-12 shrink-0 place-items-center rounded-full bg-white text-indigo-700 shadow-xl transition group-hover:scale-105 group-focus-visible:scale-105 @min-[30rem]:h-16 @min-[30rem]:w-16">
                  <Play className="ml-1 h-6 w-6 fill-current" aria-hidden="true" />
                </span>
                <span className="relative text-sm font-medium">Lire la vidéo · {TUTORIAL.duration.label}</span>
              </button>
            ) : (
              <iframe
                key={start}
                src={tutorialEmbedUrl(start)}
                title="Tutoriel CodeTranslator (YouTube)"
                className="absolute inset-0 h-full w-full"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                referrerPolicy="strict-origin-when-cross-origin"
                allowFullScreen
              />
            )}
          </div>
          <p className="px-1 text-xs text-muted">Vidéo hébergée par YouTube : son lecteur ne se charge qu’au clic, depuis youtube-nocookie.com.</p>
        </div>
        <div className="space-y-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
            <Clock className="h-4 w-4 text-accent" aria-hidden="true" />
            Chapitres
            <span className="font-normal text-muted">
              · <time dateTime={TUTORIAL.duration.iso}>{TUTORIAL.duration.label}</time>
            </span>
          </h3>
          <ol className="space-y-1">
            {TUTORIAL.chapters.map((c) => (
              <li key={c.start}>
                <button
                  type="button"
                  onClick={() => play(c.start)}
                  aria-current={start === c.start ? 'true' : undefined}
                  className="flex w-full items-baseline gap-3 rounded-lg px-2 py-1.5 text-left text-sm text-muted transition-colors hover:bg-raised hover:text-ink aria-[current]:bg-indigo-500/10 aria-[current]:text-ink"
                >
                  <span className="w-10 shrink-0 font-mono text-xs tabular-nums text-accent">{chapterTime(c.start)}</span>
                  <span className="min-w-0">
                    {c.label}
                    <span className="sr-only"> : lire la vidéo à partir de {chapterTime(c.start)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <a href={LINKS.tutorial} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 px-2 text-sm font-medium text-accent hover:underline">
            Ouvrir sur YouTube
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="sr-only"> (nouvel onglet)</span>
          </a>
        </div>
      </div>
    </LandingSection>
  );
}
