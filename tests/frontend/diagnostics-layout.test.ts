/**
 * Diagnostic rows: a badge, the message and buttons, in a wrapping flex row.
 *
 * In the narrow side panel of a project graph, a message with flex-1 alone (basis 0) never went to a line of its own:
 * it kept the few pixels left between the badge and the « Comprendre » button and was written a syllable per line.
 * The message now has a 12rem basis (ROW_MESSAGE). The panel is rendered to HTML here (esbuild, react-dom/server, no
 * browser); the widths themselves were checked in Chromium at 1440 px and 390 px (see CONTEXT.md).
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { build } from 'esbuild';
import type { AnalyzedFile, DependencyGraphData } from '../../src/types/project.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');
let tmp: string | null = null;
after(() => {
  if (tmp) fs.rmSync(tmp, { recursive: true, force: true });
});

interface Bundle {
  render: (props: Record<string, unknown>) => string;
  ROW_MESSAGE: string;
}
let loaded: Promise<Bundle> | null = null;

/** The panel and the class, bundled once by esbuild. */
function load(): Promise<Bundle> {
  loaded ??= (async () => {
    const out = await build({
      stdin: {
        contents: `
          import { createElement } from 'react';
          import { renderToStaticMarkup } from 'react-dom/server';
          import { ProjectFileInsight } from './src/components/ProjectFileInsight.tsx';
          export { ROW_MESSAGE } from './src/components/ui.tsx';
          export const render = (props) => renderToStaticMarkup(createElement(ProjectFileInsight, props));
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
      // react-dom/server is CommonJS and requires Node's own modules.
      banner: { js: "import { createRequire as __ctRequire } from 'node:module'; const require = __ctRequire(import.meta.url);" },
      define: { 'process.env.NODE_ENV': '"production"', 'import.meta.env': '{}' },
    });
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-diagnostics-'));
    const file = path.join(tmp, 'insight.mjs');
    fs.writeFileSync(file, out.outputFiles[0].text);
    return (await import(pathToFileURL(file).href)) as Bundle;
  })();
  return loaded;
}

// The two diagnostics of app/__main__.py in the demonstration « Application métier », where the problem was seen.
const MESSAGES = [
  "Le texte d'un nombre flottant, d'un booléen ou d'un tableau diffère (ex. 5.0 / 5, True / true).",
  'Le bloc __main__ est traduit en fonction exportée __runMain() ; elle doit être appelée par un lanceur.',
];

const graph: DependencyGraphData = {
  nodes: [{ id: 'app/__main__.py', kind: 'module', entry_point: true }],
  edges: [],
  cycles: [],
  order: ['app/__main__.py'],
  entry_points: [{ path: 'app/__main__.py', reason: 'Bloc if __name__ == "__main__"' }],
  unresolved: [],
  unused: [],
  unused_certainty: 'established',
  unused_reason: '',
};
const files: AnalyzedFile[] = [
  {
    path: 'app/__main__.py',
    size: 400,
    lines: 16,
    category: 'source',
    language: 'python',
    encoding: 'utf-8',
    note: '',
    status: 'translatable',
    diagnostics: [
      { code: 'NUMBER_TEXT', message: MESSAGES[0], severity: 'warning', source: 'engine' },
      { code: 'ENTRY_POINT_EXTRACTED', message: MESSAGES[1], severity: 'info', source: 'engine' },
    ],
    symbols: [],
  },
];

const escapeHtml = (text: string) => text.replace(/&/g, '&amp;').replace(/'/g, '&#x27;').replace(/"/g, '&quot;');
const escapeRegExp = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

test('in the side panel of a project graph, each diagnostic message has a basis of its own', async () => {
  const { render, ROW_MESSAGE } = await load();
  const html = render({ graph, id: 'app/__main__.py', files, languages: { source: 'python', target: 'typescript' }, onSelect: () => undefined });
  assert.match(html, /Diagnostics \(2\)/);
  for (const message of MESSAGES) {
    const span = new RegExp(`<span class="([^"]*)">${escapeRegExp(escapeHtml(message))}</span>`).exec(html);
    assert.ok(span, `the message is rendered whole: ${message}`);
    assert.equal(span[1], ROW_MESSAGE);
  }
  assert.equal((html.match(/Comprendre/g) ?? []).length, 2, 'each diagnostic keeps its « Comprendre » button');
});

test('the message class has a basis that lets it wrap, and no diagnostic row uses flex-1 alone', async () => {
  const { ROW_MESSAGE } = await load();
  assert.match(ROW_MESSAGE, /flex-\[1_1_12rem\]/);
  assert.match(ROW_MESSAGE, /min-w-0/);
  for (const name of ['ProjectFileInsight.tsx', 'TranslationInsight.tsx']) {
    const source = fs.readFileSync(path.join(ROOT, 'src/components', name), 'utf-8');
    assert.doesNotMatch(source, /min-w-0 flex-1 break-words text-ink">\{d\.message\}/, name);
    assert.match(source, /className=\{ROW_MESSAGE\}>\{d\.message\}/, name);
  }
});
