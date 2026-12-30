/**
 * The home page (src/views/HomeView.tsx, src/components/landing, src/lib/landing.ts).
 *
 * The example of the hero is checked against the engine itself: translated again, it must give
 * exactly the code the page shows, with the same correspondences. The page is then rendered to
 * HTML (bundled by esbuild, rendered by react-dom/server, no browser): text, actions, links,
 * loading and unavailable states, and what can be checked of accessibility and theming from the
 * markup and the sources. Clicks, scrolling, widths and themes in a real browser were checked by
 * hand (see CONTEXT.md).
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, describe, test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { build } from 'esbuild';
import type { CompatibilityEntry, LanguageAdapterInfo } from '../../src/types/api.ts';
import { FAQ, HERO_CORRESPONDENCES, HERO_EXAMPLE, INSTALL, LINKS, TUTORIAL, codeLines, correspondenceAt, landingStats, tokenize, tutorialEmbedUrl } from '../../src/lib/landing.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');
const LANDING = path.join(ROOT, 'src/components/landing');

function engine<T>(action: string, payload: object = {}): { status: number; body: T } {
  const run = spawnSync('python3', ['-m', 'engine.cli', action], { cwd: ROOT, input: JSON.stringify(payload), encoding: 'utf-8', timeout: 120_000 });
  assert.equal(run.status, 0, run.stderr);
  const reply = JSON.parse(run.stdout) as { http_status: number; body: T };
  return { status: reply.http_status, body: reply.body };
}

const request = {
  source_language: HERO_EXAMPLE.source.language,
  target_language: HERO_EXAMPLE.target.language,
  file_path: HERO_EXAMPLE.source.file,
  content: HERO_EXAMPLE.source.code,
};
const matrix = engine<{ matrix: CompatibilityEntry[] }>('compatibility').body.matrix;
const languages = engine<{ languages: LanguageAdapterInfo[] }>('languages').body.languages;

describe('the hero example is a real translation of the engine', () => {
  test('translated again, it gives exactly the code shown, accepted by the validator, with its warning', () => {
    const { status, body } = engine<{
      status: string;
      translated_code: string;
      diagnostics: Array<{ code: string }>;
      validation: { status: string; metadata?: { validator?: string } } | null;
    }>('translate', request);
    assert.equal(status, 200);
    assert.equal(body.status, 'completed');
    assert.equal(body.translated_code, HERO_EXAMPLE.target.code, 'the engine changed: copy its new output into src/lib/landing.ts');
    assert.equal(body.validation?.status, 'passed');
    assert.equal(body.validation?.metadata?.validator, HERO_EXAMPLE.validator);
    assert.deepEqual(
      body.diagnostics.map((d) => d.code),
      [HERO_EXAMPLE.warning],
    );
  });

  test('each correspondence shown is one the engine’s mapping gives', () => {
    const { body } = engine<{
      entries: Array<{ node_type: string; kind: string | null; source: { start: { line: number }; end: { line: number } }; targets: Array<{ start_line: number; end_line: number }> }>;
    }>('translation_mapping', request);
    for (const c of HERO_CORRESPONDENCES) {
      if (c.kind === 'function') {
        const fn = body.entries.find((e) => e.node_type === 'function');
        assert.ok(fn, 'no function in the mapping');
        assert.equal(fn.source.start.line, c.source[0]);
        assert.equal(fn.targets[0].start_line, c.target[0]);
        continue;
      }
      const hit = body.entries.find(
        (e) =>
          e.node_type === 'statement' &&
          e.kind === c.kind &&
          e.source.start.line === c.source[0] &&
          e.source.end.line === c.source[1] &&
          e.targets.some((t) => t.start_line === c.target[0] && t.end_line === c.target[1]),
      );
      assert.ok(hit, `correspondence ${c.id} is not in the engine’s mapping`);
    }
  });

  test('the lines the engine adds are the helper it writes, after the excerpt', () => {
    const lines = codeLines(HERO_EXAMPLE.target.code);
    const added = HERO_CORRESPONDENCES.find((c) => c.added)!.added!;
    assert.match(lines[added[0] - 1], /^\/\*\*/);
    assert.match(lines[added[0]], /^function __pyDivisor\(/);
    assert.equal(lines[added[1] - 1], '}');
    assert.equal(added[1], lines.length);
    assert.equal(lines[HERO_EXAMPLE.target.excerptLines - 1], '}');
    assert.ok(added[0] > HERO_EXAMPLE.target.excerptLines);
  });

  test('a clicked line selects the innermost correspondence', () => {
    assert.equal(correspondenceAt('source', 3)?.id, 'condition');
    assert.equal(correspondenceAt('target', 7)?.id, 'loop');
    assert.equal(correspondenceAt('target', 15)?.id, 'division');
    assert.equal(correspondenceAt('target', 11), null);
  });
});

describe('syntax colouring of the example', () => {
  test('tokens give each line back unchanged', () => {
    for (const side of [HERO_EXAMPLE.source, HERO_EXAMPLE.target]) {
      for (const line of codeLines(side.code)) assert.equal(tokenize(line, side.language).map((t) => t.text).join(''), line);
    }
  });

  test('keywords, types, calls, strings, numbers and comments are told apart', () => {
    const kinds = (line: string, lang: string) => Object.fromEntries(tokenize(line, lang).filter((t) => t.kind !== 'plain').map((t) => [t.text.trim(), t.kind]));
    assert.deepEqual(kinds('def moyenne(notes: list[float]) -> float:', 'python'), { def: 'keyword', moyenne: 'function', list: 'type', float: 'type' });
    const ts = kinds('  return total / __pyDivisor(notes.length, "division by zero");', 'typescript');
    assert.equal(ts.return, 'keyword');
    assert.equal(ts.__pyDivisor, 'function');
    assert.equal(ts['"division by zero"'], 'string');
    assert.equal(kinds('    return 0.0', 'python')['0.0'], 'number');
    assert.equal(tokenize('/** Diviseur Python */', 'typescript')[0].kind, 'comment');
  });
});

describe('figures of the page come from the engine', () => {
  test('directions, languages and statuses are those of the compatibility matrix', () => {
    const stats = landingStats(matrix, languages);
    const declared = matrix.filter((e) => e.status !== 'unavailable');
    assert.equal(stats.directions, declared.length);
    assert.ok(stats.directions >= 18);
    assert.equal(stats.allExperimental, declared.every((e) => e.status === 'experimental'));
    for (const d of declared) {
      assert.ok(stats.languages.includes(d.source) && stats.languages.includes(d.target));
      assert.ok(stats.sources.includes(d.source) && stats.targets.includes(d.target));
    }
    assert.ok(!stats.languages.includes('demo-exp'), 'a connector without a direction is not a language of the page');
  });

  test('without an answer there is nothing to show, and nothing is invented', () => {
    const empty = landingStats([], []);
    assert.deepEqual(empty, { directions: 0, languages: [], sources: [], targets: [], allExperimental: false });
  });

  test('no figure of the engine is typed in the components of the page', () => {
    for (const file of fs.readdirSync(LANDING)) {
      const text = fs.readFileSync(path.join(LANDING, file), 'utf-8');
      assert.doesNotMatch(text, /\b(18|2095)\b|dix-huit/i, `${file} writes a figure of the engine by hand`);
    }
  });
});

describe('official links', () => {
  test('the repository is the remote of this checkout, the anchors exist', async () => {
    const config = fs.readFileSync(path.join(ROOT, '.git/config'), 'utf-8');
    const origin = /\[remote "origin"\][^[]*?url = (\S+)/.exec(config)?.[1]?.replace(/\.git$/, '');
    assert.equal(LINKS.repository, origin);
    const readme = fs.readFileSync(path.join(ROOT, 'README.md'), 'utf-8');
    assert.match(readme, /^## 📦 Installation sous Debian \(paquet \.deb\)$/m);
    assert.equal(LINKS.installation, `${origin}#-installation-sous-debian-paquet-deb`);
    assert.ok(fs.statSync(path.join(ROOT, 'docs')).isDirectory());
    assert.equal(LINKS.documentation, `${origin}/tree/main/docs`);
    assert.match(fs.readFileSync(path.join(ROOT, 'LICENSE'), 'utf-8'), /^MIT License/);
    assert.ok(readme.includes(LINKS.releases), 'the releases page is the one the README gives');
  });
});

describe('installation with curl', () => {
  const script = path.join(ROOT, 'install.sh');
  const source = fs.readFileSync(script, 'utf-8');

  test('the command fetches install.sh of this repository, on main', () => {
    const repo = new URL(LINKS.repository).pathname;
    assert.equal(INSTALL.url, `https://raw.githubusercontent.com${repo}/main/install.sh`);
    assert.equal(INSTALL.command, `curl -fsSL ${INSTALL.url} | sh`);
    assert.equal(LINKS.installScript, `${LINKS.repository}/blob/main/install.sh`);
    assert.ok(source.includes(INSTALL.command), 'the script gives the same command in its header');
    assert.ok(source.includes(`REPOSITORY="${LINKS.repository}"`), 'the script downloads from this repository');
  });

  test('the script is valid POSIX sh, and installs the published version, which has its tag', () => {
    const check = spawnSync('sh', ['-n', script], { encoding: 'utf-8' });
    assert.equal(check.status, 0, check.stderr);
    const version = /^DEFAULT_VERSION="([^"]+)"$/m.exec(source)?.[1];
    const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf-8')) as { version: string };
    assert.equal(version, pkg.version, 'install.sh installs the version of package.json');
    const tag = spawnSync('git', ['tag', '-l', `v${version}`], { cwd: ROOT, encoding: 'utf-8' });
    assert.equal(tag.stdout.trim(), `v${version}`, `tag v${version} is missing: the download would fail`);
  });

  test('on Windows the script stops before anything is downloaded, as the page says', () => {
    const shim = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-install-'));
    try {
      fs.writeFileSync(path.join(shim, 'uname'), '#!/bin/sh\n[ "$1" = -s ] && echo MINGW64_NT-10.0 || echo x86_64\n', { mode: 0o755 });
      const run = spawnSync('sh', [script], {
        encoding: 'utf-8',
        env: { ...process.env, PATH: `${shim}:${process.env.PATH}`, HOME: shim },
      });
      assert.equal(run.status, 1);
      assert.match(run.stderr, /Windows n'est pas encore pris en charge/);
      assert.doesNotMatch(run.stdout, /Téléchargement/);
      assert.deepEqual(fs.readdirSync(shim), ['uname'], 'nothing written in HOME');
    } finally {
      fs.rmSync(shim, { recursive: true, force: true });
    }
    assert.equal(INSTALL.platforms.find((p) => p.id === 'windows')?.status, 'unsupported');
  });

  test('only Linux is said to be tried, as the script says', () => {
    assert.deepEqual(INSTALL.platforms.filter((p) => p.status === 'tried').map((p) => p.id), ['linux']);
    assert.match(source, /Essayé sous Linux x86-64/);
    assert.match(source, /macOS : non essayé/);
  });
});

// ------------------------------------------------------------------------------------------------
// Rendering, without a browser: the page is bundled with esbuild and rendered to HTML.

type Element = unknown;
interface Rendered {
  HomeView: (props: { onNavigate: () => void }) => Element;
  LanguagesShowcase: (props: Record<string, unknown>) => Element;
  render: (element: Element) => string;
  h: (type: unknown, props: Record<string, unknown>) => Element;
}
let tmp: string | null = null;
let loaded: Promise<Rendered> | null = null;

/** Bundled once, on the first test that renders; a failure here fails only the rendering tests. */
function load(): Promise<Rendered> {
  loaded ??= (async () => {
    const out = await build({
      stdin: {
        contents: `
          import { createElement } from 'react';
          import { renderToStaticMarkup } from 'react-dom/server';
          export { HomeView } from './src/views/HomeView.tsx';
          export { LanguagesShowcase } from './src/components/landing/LanguagesShowcase.tsx';
          export const render = renderToStaticMarkup;
          export const h = createElement;
        `,
        resolveDir: ROOT,
        loader: 'tsx',
      },
      bundle: true,
      format: 'esm',
      platform: 'node',
      jsx: 'automatic',
      write: false,
      logLevel: 'silent',
      // The logo of the footer, as Vite would give its URL.
      loader: { '.svg': 'dataurl' },
      // react-dom/server is CommonJS and requires Node's own modules.
      banner: { js: "import { createRequire as __ctRequire } from 'node:module'; const require = __ctRequire(import.meta.url);" },
      define: { 'process.env.NODE_ENV': '"production"', 'import.meta.env': '{}' },
    });
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-landing-'));
    const file = path.join(tmp, 'landing.mjs');
    fs.writeFileSync(file, out.outputFiles[0].text);
    return (await import(pathToFileURL(file).href)) as Rendered;
  })();
  return loaded;
}
after(() => {
  if (tmp) fs.rmSync(tmp, { recursive: true, force: true });
});

const decode = (html: string) =>
  html.replace(/&#x27;|&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
const text = (html: string) => decode(html.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ');
const tags = (html: string, tag: string) => [...html.matchAll(new RegExp(`<${tag}\\b([^>]*)>([\\s\\S]*?)</${tag}>`, 'g'))].map((m) => ({ attrs: m[1], inner: m[2] }));
const attr = (attrs: string, name: string) => new RegExp(`\\b${name}="([^"]*)"`).exec(attrs)?.[1];

describe('the home page, rendered', () => {
  const home = async () => {
    const ui = await load();
    return ui.render(ui.h(ui.HomeView, { onNavigate: () => undefined }));
  };

  test('the hero says the promise of the product in its own words', async () => {
    const html = await home();
    const h1 = tags(html, 'h1');
    assert.equal(h1.length, 1, 'one title for the page');
    assert.equal(text(h1[0].inner).trim(), 'Le code change de langage. Pas d’idée.');
    const all = text(html);
    assert.ok(all.includes('Traduisez votre code, explorez ses transformations et comprenez ce qui se passe réellement derrière chaque ligne.'));
    assert.ok(all.includes('Un moteur déterministe, une approche transparente et une IA facultative. Vos projets restent sur votre machine.'));
    assert.ok(all.includes('Traduisez. Explorez. Comprenez.'));
    assert.ok(all.includes('Exemple pédagogique'), 'the example of the hero says what it is');
  });

  test('every action opens a screen of the application', async () => {
    const html = await home();
    const buttons = tags(html, 'button');
    const nav = (label: string) => buttons.find((b) => text(b.inner).includes(label));
    assert.equal(attr(nav('Essayer CodeTranslator')!.attrs, 'data-nav'), 'translate');
    assert.equal(attr(nav('Ouvrir la traduction')!.attrs, 'data-nav'), 'translate');
    assert.equal(attr(nav('Ouvrir la découverte')!.attrs, 'data-nav'), 'learn');
    assert.equal(attr(nav('Ouvrir le laboratoire')!.attrs, 'data-nav'), 'lab');
    assert.equal(attr(nav('Ouvrir les projets')!.attrs, 'data-nav'), 'projects');
    assert.equal(attr(nav('Suivre le parcours guidé')!.attrs, 'data-nav'), 'learn');
    // The second action stays on the page: it scrolls to the section that exists.
    const discover = nav('Découvrir comment ça marche')!;
    assert.equal(attr(discover.attrs, 'data-nav'), undefined);
    assert.match(html, /<section id="fonctionnement"/);
    for (const b of buttons) assert.equal(attr(b.attrs, 'type'), 'button', `a button without type: ${text(b.inner)}`);
  });

  test('in-page links lead to sections of the page', async () => {
    const html = await home();
    const nav = /<nav aria-label="Sur cette page"[^>]*>([\s\S]*?)<\/nav>/.exec(html)![1];
    const anchors = [...nav.matchAll(/href="#([^"]+)"/g)].map((m) => m[1]);
    assert.equal(anchors.length, 8);
    for (const id of anchors) assert.match(html, new RegExp(`<section id="${id}"`), `no section #${id}`);
  });

  test('the video tutorial asks nothing of YouTube until it is started', async () => {
    const html = await home();
    const section = /<section id="tutoriel"[\s\S]*?<\/section>/.exec(html)?.[0];
    assert.ok(section, 'no section #tutoriel');
    assert.doesNotMatch(html, /<iframe|(?:src|href)="[^"]*(?:youtube-nocookie|ytimg|googlevideo)/, 'the page loads something from YouTube before a click');
    const buttons = tags(section, 'button').map((b) => text(b.inner));
    assert.ok(buttons.some((b) => b.includes(`Lire la vidéo · ${TUTORIAL.duration.label}`)));
    assert.equal(buttons.filter((b) => b.includes(': lire la vidéo à partir de')).length, TUTORIAL.chapters.length);
    assert.match(section, new RegExp(`href="${LINKS.tutorial.replace(/[.?]/g, '\\$&')}"`));
    // Chapters in order, inside the video; the player starts at the chapter, with no share tracker.
    const starts = TUTORIAL.chapters.map((c) => c.start);
    assert.deepEqual(starts, [...starts].sort((a, b) => a - b));
    assert.equal(starts[0], 0);
    assert.ok(starts.at(-1)! < 9 * 60 + 51);
    assert.equal(tutorialEmbedUrl(69), `https://www.youtube-nocookie.com/embed/${TUTORIAL.videoId}?autoplay=1&rel=0&hl=fr&start=69`);
    assert.doesNotMatch(tutorialEmbedUrl(0), /start=|si=/);
  });

  test('GitHub, documentation, installation and licence point to the official addresses, in a new tab', async () => {
    const html = await home();
    const links = tags(html, 'a').filter((a) => attr(a.attrs, 'href')?.startsWith('http'));
    const hrefs = new Set(links.map((a) => attr(a.attrs, 'href')));
    for (const href of [LINKS.repository, LINKS.documentation, LINKS.installation, LINKS.license, LINKS.releases, LINKS.installScript]) assert.ok(hrefs.has(href), `missing ${href}`);
    for (const href of hrefs) assert.ok(Object.values(LINKS).includes(href as never), `unknown link ${href}`);
    for (const a of links) {
      assert.equal(attr(a.attrs, 'target'), '_blank');
      assert.equal(attr(a.attrs, 'rel'), 'noopener noreferrer');
      assert.ok(text(a.inner).includes('(nouvel onglet)'), 'a link that opens a tab says so');
    }
    const github = links.find((a) => text(a.inner).includes('Voir le code source GitHub'));
    assert.equal(attr(github!.attrs, 'href'), LINKS.repository);
  });

  test('the curl command is shown with a copy button, how to read the script first, and the status of each system', async () => {
    const html = await home();
    const all = text(html);
    assert.ok(all.includes(INSTALL.command));
    for (const line of INSTALL.readFirst) assert.ok(all.includes(line), `missing ${line}`);
    assert.ok(tags(html, 'button').some((b) => attr(b.attrs, 'aria-label') === 'Copier la commande d’installation'));
    for (const p of INSTALL.platforms) assert.ok(all.includes(p.note), `missing the note for ${p.name}`);
    assert.ok(all.includes('Non essayé') && all.includes('Pas encore'));
  });

  test('the FAQ asks its seven questions, each one a native disclosure', async () => {
    const html = await home();
    const details = tags(html, 'details').filter((d) => attr(d.attrs, 'name') === 'faq');
    assert.equal(details.length, 7);
    const visible = (html: string) => text(html.replace(/<span aria-hidden="true"[^>]*>[\s\S]*?<\/span>/g, '')).trim();
    assert.deepEqual(details.map((d) => visible(tags(d.inner, 'summary')[0].inner)), FAQ.map((f) => f.question));
    for (const f of FAQ) assert.ok(f.answer.length < 330, `answer too long: ${f.id}`);
  });

  test('while the engine has not answered, the page waits and invents no figure', async () => {
    const html = await home();
    const all = text(html);
    assert.ok(all.includes('Lecture des sens de traduction du moteur'));
    assert.match(html, /aria-label="Chargement des sens de traduction"/);
    assert.doesNotMatch(all, /\d+ sens de traduction|\d+ langages/);
    assert.ok(all.includes('Version indisponible'));
  });

  test('accessibility of the markup: titles in order, labels, unique ids, hidden decorations', async () => {
    const html = await home();
    const levels = [...html.matchAll(/<h([1-6])\b/g)].map((m) => Number(m[1]));
    assert.equal(levels[0], 1);
    levels.reduce((prev, cur) => {
      assert.ok(cur <= prev + 1, `a title jumps from h${prev} to h${cur}`);
      return cur;
    });
    const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
    assert.equal(new Set(ids).size, ids.length, 'duplicate ids');
    for (const m of html.matchAll(/aria-labelledby="([^"]+)"/g)) assert.ok(ids.includes(m[1]), `aria-labelledby points to nothing: ${m[1]}`);
    for (const svg of html.matchAll(/<svg\b([^>]*)>/g)) assert.ok(/aria-hidden="true"/.test(svg[1]) || /role="img"/.test(svg[1]), 'an SVG that is neither hidden nor labelled');
    for (const b of tags(html, 'button')) assert.ok(text(b.inner).trim() || attr(b.attrs, 'aria-label'), 'a button without a name');
    for (const s of tags(html, 'section')) assert.ok(attr(s.attrs, 'aria-labelledby'), 'a section without a title');
    assert.equal(tags(html, 'img').length, 0);
  });
});

describe('the languages section, with the engine’s answer and without it', () => {
  const stats = landingStats(matrix, languages);
  const show = async (props: Record<string, unknown>) => {
    const ui = await load();
    return ui.render(ui.h(ui.LanguagesShowcase, { matrix: [], stats: null, onRetry: () => undefined, onNavigate: () => undefined, ...props }));
  };

  test('ready: the figures, the experimental status and one action per direction, all from the matrix', async () => {
    const html = await show({ matrix, stats, state: 'ready' });
    const all = text(html);
    assert.ok(all.includes(`${stats.directions} sens`));
    assert.ok(all.includes(`${stats.languages.length} langages`));
    if (stats.allExperimental) assert.ok(all.includes('Tous les sens sont expérimentaux'));
    const tries = tags(html, 'button').filter((b) => attr(b.attrs, 'aria-label')?.startsWith('Essayer '));
    assert.equal(tries.length, stats.directions);
    for (const b of tries) {
      assert.equal(attr(b.attrs, 'data-nav'), 'translate');
      assert.ok(attr(b.attrs, 'aria-label')!.endsWith('(expérimental)'));
    }
  });

  test('unavailable: an alert and a way to try again, no figure', async () => {
    const html = await show({ state: 'error', error: 'Impossible de contacter l’API locale.' });
    assert.match(html, /role="alert"/);
    const all = text(html);
    assert.ok(all.includes('Moteur indisponible'));
    assert.ok(all.includes('Impossible de contacter l’API locale.'));
    assert.ok(tags(html, 'button').some((b) => /Réessayer/.test(text(b.inner))));
    assert.doesNotMatch(all, /\d+ sens|\d+ langages/);
  });

  test('loading: a status, no figure', async () => {
    const html = await show({ state: 'loading' });
    assert.match(html, /role="status"/);
    assert.doesNotMatch(text(html), /\d+ sens|\d+ langages/);
  });
});

describe('both themes', () => {
  test('colours come from the theme variables, or carry a dark variant', () => {
    for (const file of fs.readdirSync(LANDING)) {
      const source = fs.readFileSync(path.join(LANDING, file), 'utf-8');
      assert.doesNotMatch(source, /#[0-9a-f]{3,8}\b/i, `${file}: a hexadecimal colour ignores the theme`);
      // A fixed neutral (white, black, slate, gray…) as a background or a text colour needs a dark: twin,
      // except on the coloured blocks (gradients of indigo and violet), which are the same in both themes.
      for (const line of source.split('\n')) {
        const neutrals = line.match(/(?<![\w:-])(bg|text)-(white|black|slate-\d+|gray-\d+|zinc-\d+|neutral-\d+)\b/g) ?? [];
        if (!neutrals.length || /from-indigo|from-violet|text-white|bg-white\/|bg-white px|text-indigo-700/.test(line)) continue;
        assert.ok(/dark:/.test(line), `${file}: ${neutrals.join(', ')} without a dark variant`);
      }
    }
  });

  test('the colours of the example code are theme variables', () => {
    const css = fs.readFileSync(path.join(ROOT, 'src/index.css'), 'utf-8');
    for (const kind of ['keyword', 'type', 'function', 'string', 'number', 'comment']) {
      const rule = new RegExp(`\\.ct-tok-${kind} \\{[^}]*color: var\\(--ct-`).exec(css);
      assert.ok(rule, `.ct-tok-${kind} does not use a theme variable`);
    }
  });

  test('animations stop with reduced motion', () => {
    const css = fs.readFileSync(path.join(ROOT, 'src/index.css'), 'utf-8');
    assert.match(css, /@media \(prefers-reduced-motion: reduce\) \{\s*\.ct-reveal,\s*\.ct-step-link \{\s*opacity: 1 !important;\s*transform: none !important;/);
    const shared = fs.readFileSync(path.join(LANDING, 'shared.tsx'), 'utf-8');
    assert.match(shared, /prefers-reduced-motion: reduce/);
  });
});
