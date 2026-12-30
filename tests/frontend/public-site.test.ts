/**
 * The public site (site.html, src/site, npm run build:site): the home page of the application for a static host such
 * as Cloudflare Pages, with no local server behind it.
 *
 * Its figures come from src/site/snapshot.json, which must still be what the engine says (scripts/site_snapshot.py
 * --check) for the published version of package.json. The page is bundled with esbuild and rendered to HTML
 * (react-dom/server, no browser): it must call no API, show no "engine unavailable" state, and every action must lead
 * to the installation. The rendering in a browser was checked by hand (see CONTEXT.md).
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, describe, test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { build, type Metafile } from 'esbuild';

const ROOT = path.resolve(import.meta.dirname, '../..');
const snapshot = JSON.parse(fs.readFileSync(path.join(ROOT, 'src/site/snapshot.json'), 'utf-8'));
const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf-8'));

describe('the snapshot of the engine', () => {
  test('is what the engine says now, for the published version', () => {
    const run = spawnSync('python3', ['scripts/site_snapshot.py', '--check'], { cwd: ROOT, encoding: 'utf-8' });
    assert.equal(run.status, 0, run.stderr || run.stdout);
    assert.equal(snapshot.release.version, pkg.version);
    assert.match(fs.readFileSync(path.join(ROOT, 'CHANGELOG.md'), 'utf-8'), new RegExp(`^## ${pkg.version.replace(/\./g, '\\.')} — ${snapshot.release.released_on}\\b`, 'm'));
  });

  test('keeps only the declared directions and the connectors by id', () => {
    assert.ok(snapshot.matrix.length > 0);
    assert.ok(snapshot.matrix.every((e: { status: string }) => e.status !== 'unavailable'));
    for (const entry of snapshot.matrix) assert.deepEqual(Object.keys(entry), ['source', 'target', 'status', 'conformance_tests_passed', 'notes']);
    for (const language of snapshot.languages) assert.deepEqual(Object.keys(language), ['language_id', 'display_name', 'status']);
  });
});

// ------------------------------------------------------------------------------------------------
// Rendering, without a browser.

interface Rendered {
  html: string;
  inputs: string[];
}
let tmp: string | null = null;
after(() => {
  if (tmp) fs.rmSync(tmp, { recursive: true, force: true });
});
let loaded: Promise<Rendered> | null = null;

function load(): Promise<Rendered> {
  loaded ??= (async () => {
    const options = {
      bundle: true,
      format: 'esm' as const,
      platform: 'node' as const,
      jsx: 'automatic' as const,
      write: false,
      logLevel: 'silent' as const,
      metafile: true,
      loader: { '.svg': 'dataurl' as const },
      banner: { js: "import { createRequire as __ctRequire } from 'node:module'; const require = __ctRequire(import.meta.url);" },
      define: { 'process.env.NODE_ENV': '"production"', 'import.meta.env': '{}' },
    };
    // What the site ships: its entry, as Vite builds it (CSS left aside).
    const entry = await build({ ...options, entryPoints: [path.join(ROOT, 'src/site/main.tsx')], loader: { ...options.loader, '.css': 'empty' } });
    const out = await build({
      ...options,
      stdin: {
        contents: `
          import { createElement } from 'react';
          import { renderToStaticMarkup } from 'react-dom/server';
          import { PublicSite } from './src/site/PublicSite.tsx';
          export const html = renderToStaticMarkup(createElement(PublicSite));
        `,
        resolveDir: ROOT,
        loader: 'tsx',
      },
    });
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-site-'));
    const file = path.join(tmp, 'site.mjs');
    const [bundle] = out.outputFiles ?? [];
    assert.ok(bundle, 'esbuild wrote no bundle');
    fs.writeFileSync(file, bundle.text);
    const { html } = (await import(pathToFileURL(file).href)) as { html: string };
    return { html, inputs: Object.keys((entry.metafile as Metafile).inputs) };
  })();
  return loaded;
}

const decode = (html: string) => html.replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, '&');
const text = (html: string) => decode(html.replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ');

describe('the public site', () => {
  test('ships neither the API client nor the engine hook', async () => {
    const { inputs } = await load();
    assert.ok(inputs.includes('src/site/PublicSite.tsx'), inputs.join(', '));
    for (const name of ['src/lib/api.ts', 'src/lib/useEngine.ts', 'src/App.tsx', 'src/views/HomeView.tsx']) assert.ok(!inputs.includes(name), `${name} is in the bundle of the site`);
  });

  test('every action leads to the installation, which is on the page', async () => {
    const { html } = await load();
    const navs = [...html.matchAll(/data-nav="([^"]+)"/g)].map((m) => m[1]);
    assert.ok(navs.length >= 2, 'the header and the hero lead to the installation');
    assert.deepEqual([...new Set(navs)], ['install']);
    assert.match(html, /id="installation"/);
    assert.match(text(html), /Installer CodeTranslator/);
    for (const app of ['Suivre le parcours guidé', 'Ouvrir la traduction', 'Ouvrir la découverte', 'Ouvrir le laboratoire', 'Ouvrir les projets', 'Essayer CodeTranslator']) {
      assert.ok(!text(html).includes(app), `the site offers « ${app} », a screen it does not have`);
    }
    assert.doesNotMatch(html, /aria-label="Essayer /, 'a direction is offered as something to try');
  });

  test('shows the directions of the snapshot, never an unavailable engine', async () => {
    const { html } = await load();
    const page = text(html);
    const directions = snapshot.matrix.length;
    assert.match(page, new RegExp(`${directions} sens de traduction`));
    assert.match(page, new RegExp(`Relevé dans le moteur ${snapshot.engine_version.replace(/\./g, '\\.')} de la préversion ${snapshot.release.version.replace(/\./g, '\\.')}`));
    for (const absent of ['ne répond pas', 'Moteur indisponible', 'lu en direct', 'Chargement des sens', 'Version indisponible']) assert.ok(!page.includes(absent), absent);
    // One chip per direction, named for screen readers, none of them a button.
    const chips = [...html.matchAll(/<span aria-label="([^"]+ → [^"]+)"/g)].map((m) => m[1]);
    assert.equal(chips.length, directions, chips.join(' | '));
  });

  test('names the published version in its footer and links to what it cannot show', async () => {
    const { html } = await load();
    assert.match(text(html), new RegExp(`Dernière préversion ${pkg.version.replace(/\./g, '\\.')} · sortie le \\d+ \\S+ \\d{4}`));
    const readme = fs.readFileSync(path.join(ROOT, 'README.md'), 'utf-8');
    assert.match(html, /href="https:\/\/github\.com\/jeanpierrenouhailler-dot\/codetranslator#-ce-qui-est-traduit-ce-qui-est-bloqué"/);
    assert.match(readme, /^## 🧩 Ce qui est traduit, ce qui est bloqué$/m, 'the README anchor of « Voir le détail par sens »');
  });

  test('is built from site.html into dist/site', () => {
    const page = fs.readFileSync(path.join(ROOT, 'site.html'), 'utf-8');
    assert.match(page, /<script type="module" src="\/src\/site\/main\.tsx"><\/script>/);
    assert.match(page, /<html lang="fr">/);
    assert.equal(pkg.scripts['build:site'], 'vite build --mode site');
    assert.match(fs.readFileSync(path.join(ROOT, 'vite.config.ts'), 'utf-8'), /const SITE_OUT = 'dist\/site';/);
  });
});
