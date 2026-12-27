/**
 * Logic of the interface (src/lib), checked without a browser: what the screens derive from the
 * engine's answers. The real compatibility matrix comes from the engine itself (engine.cli), so the
 * interface is tested against what it will receive, not against a copy.
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { describe, test } from 'node:test';
import type { CompatibilityEntry, DiagnosticItem, LanguageAdapterInfo, TranslationJobRecord, TranslationOutcome } from '../../src/types/api.ts';
import {
  availableDirections,
  groupBy,
  hasDirection,
  languagesInPlay,
  pairTotals,
  suiteTotals,
  targetsOf,
  unavailableReason,
} from '../../src/lib/compat.ts';
import { explainDiagnostics, pipelineSteps } from '../../src/lib/explain.ts';
import { dailyActivity, dayKey, facets, filterJobs, groupByDay, EMPTY_FILTER } from '../../src/lib/history.ts';
import { circleLayout, curvedLink, ringArcs } from '../../src/lib/geometry.ts';
import { LANGUAGE_STYLES, languageColor, languageName, languagePalette, scopeOf } from '../../src/lib/languages.ts';
import { EMPTY_PROGRESS, parseProgress, withDirection, withMilestone } from '../../src/lib/progress.ts';
import { BLOCKED_SAMPLE, defaultPath, sampleFor } from '../../src/lib/samples.ts';
import { DIRECTION_SCOPE, scopeOfDirection } from '../../src/lib/scope.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');

function engine<T>(action: string): T {
  const run = spawnSync('python3', ['-m', 'engine.cli', action], { cwd: ROOT, input: '{}', encoding: 'utf-8', timeout: 60_000 });
  assert.equal(run.status, 0, run.stderr);
  const reply = JSON.parse(run.stdout) as { http_status: number; body: T };
  assert.equal(reply.http_status, 200);
  return reply.body;
}

const matrix = engine<{ matrix: CompatibilityEntry[] }>('compatibility').matrix;
const languages = engine<{ languages: LanguageAdapterInfo[] }>('languages').languages;
const pairs = (() => {
  const registry = fs.readFileSync(path.join(ROOT, 'languages/registry.py'), 'utf-8');
  const block = /TRANSLATION_PAIRS = frozenset\(\{([\s\S]*?)\}\)/.exec(registry)![1];
  return [...block.matchAll(/\("([\w-]+)", "([\w-]+)"\)/g)].map((m) => `${m[1]}->${m[2]}`).sort();
})();

describe('directions come from the engine', () => {
  test('the available directions are exactly the engine’s translation pairs', () => {
    const shown = availableDirections(matrix).map((d) => `${d.source}->${d.target}`).sort();
    assert.deepEqual(shown, pairs);
    assert.ok(shown.length >= 18);
  });

  test('a direction is available only where the engine says so', () => {
    assert.equal(hasDirection(matrix, 'python', 'typescript'), true);
    assert.equal(hasDirection(matrix, 'python', 'ruby'), false);
    assert.equal(hasDirection(matrix, 'rust', 'python'), false);
    for (const target of targetsOf(matrix, 'python')) assert.ok(pairs.includes(`python->${target}`));
  });

  test('groups by target hold every direction once, largest first', () => {
    const groups = groupBy(matrix, 'target');
    assert.equal(groups.reduce((n, g) => n + g.others.length, 0), pairs.length);
    for (let i = 1; i < groups.length; i += 1) assert.ok(groups[i - 1].others.length >= groups[i].others.length);
  });

  test('languages without a direction are set apart, not hidden', () => {
    const { active, idle } = languagesInPlay(matrix, languages);
    assert.equal(active.length + idle.length, languages.length);
    assert.ok(idle.includes('demo-exp'));
    assert.ok(active.includes('python'));
  });

  test('an unavailable direction is explained with what exists', () => {
    const reason = unavailableReason(matrix, 'python', 'ruby');
    assert.match(reason, /Pas de sens Python → Ruby/);
    assert.match(reason, /TypeScript/);
    assert.match(unavailableReason(matrix, 'rust', 'python'), /ne traduit pas encore depuis Rust/);
  });
});

describe('conformance figures', () => {
  const results = JSON.parse(fs.readFileSync(path.join(ROOT, 'engine/conformance/results/conformance.json'), 'utf-8')) as {
    directions: Record<string, { cases: Array<{ expect: string }> }>;
  };

  test('identical, warned and blocked match the recorded suite for every direction', () => {
    for (const d of availableDirections(matrix)) {
      const totals = pairTotals(d.entry);
      assert.ok(totals, `${d.source}->${d.target} has no verification`);
      const recorded = results.directions[`${d.source}->${d.target}`].cases;
      const count = (kind: string) => recorded.filter((c) => c.expect === kind).length;
      assert.equal(totals.cases, recorded.length, `${d.source}->${d.target}`);
      assert.equal(totals.same, count('same'), `${d.source}->${d.target} same`);
      assert.equal(totals.warned, count('warned'), `${d.source}->${d.target} warned`);
      assert.equal(totals.blocked, count('blocked'), `${d.source}->${d.target} blocked`);
    }
  });

  test('the suite totals add the directions up', () => {
    const totals = suiteTotals(matrix);
    const cases = Object.values(results.directions).reduce((n, d) => n + d.cases.length, 0);
    assert.equal(totals.directions, pairs.length);
    assert.equal(totals.cases, cases);
    assert.equal(totals.same + totals.warned + totals.blocked, cases);
  });

  test('a direction never run gives no figure', () => {
    const entry = { ...matrix[0], verification: undefined };
    assert.equal(pairTotals(entry), null);
  });
});

describe('every language and direction has its look, example and scope', () => {
  test('a colour and a short name for every connector', () => {
    for (const lang of languages) assert.ok(LANGUAGE_STYLES[lang.language_id], `style missing for ${lang.language_id}`);
    assert.equal(languageName('csharp'), 'C#');
    assert.equal(languageName('inconnu'), 'inconnu');
    assert.equal(languageColor('cpp'), 'var(--lang-cpp, #64748b)');
  });

  test('light and dark palettes define the same variables, all distinct within a theme', () => {
    const light = languagePalette(false);
    const dark = languagePalette(true);
    assert.deepEqual(Object.keys(light), Object.keys(dark));
    assert.equal(new Set(Object.values(light)).size, Object.keys(light).length);
    assert.equal(new Set(Object.values(dark)).size, Object.keys(dark).length);
  });

  test('an example for every source, and a scope sentence for every direction', () => {
    for (const pair of pairs) {
      const [source, target] = pair.split('->');
      const sample = sampleFor(source, target);
      assert.ok(sample && sample.code.length > 20, `example missing for ${pair}`);
      assert.ok(scopeOfDirection(source, target), `scope missing for ${pair}`);
    }
    for (const key of Object.keys(DIRECTION_SCOPE)) assert.ok(pairs.includes(key), `scope of a direction the engine lacks: ${key}`);
    assert.equal(sampleFor('python', 'rust')!.path, 'examples/notes.py');
    assert.equal(defaultPath('kotlin', ['.kt']), 'examples/sample.kt');
    assert.match(BLOCKED_SAMPLE.code, /class Service/);
  });

  test('the scope of a connector is read from its display name', () => {
    assert.equal(scopeOf('C# 12 (sous-ensemble, comme .NET 10)'), 'sous-ensemble, comme .NET 10');
    assert.equal(scopeOf('Python'), '');
  });
});

const diag = (code: string, severity: DiagnosticItem['severity'], message = code): DiagnosticItem => ({ code, severity, message, source: 'test' });
const outcome = (patch: Partial<TranslationOutcome>): TranslationOutcome => ({
  status: 'completed',
  source_language: 'python',
  target_language: 'typescript',
  file_path: 'a.py',
  message: '',
  diagnostics: [],
  ...patch,
});

describe('steps of a translation, as the engine reports them', () => {
  test('before any answer, every step waits', () => {
    assert.deepEqual(pipelineSteps(null).map((s) => s.state), ['pending', 'pending', 'pending', 'pending', 'pending']);
  });

  test('a verified translation goes through every step', () => {
    const steps = pipelineSteps(
      outcome({
        ir_module: {},
        translated_code: 'x',
        validation: { status: 'passed', language_id: 'typescript', message: '', syntax_valid: true, functional_valid: null, diagnostics: [], metadata: { validator: 'tsc', isolation: 'bubblewrap' } },
      })
    );
    assert.deepEqual(steps.map((s) => s.state), ['done', 'done', 'done', 'done', 'done']);
  });

  test('a target checked outside the sandbox, or not checked, is a reservation', () => {
    const outside = pipelineSteps(
      outcome({ ir_module: {}, translated_code: 'x', validation: { status: 'passed', language_id: 'ts', message: '', syntax_valid: true, functional_valid: null, diagnostics: [], metadata: { isolation: 'none' } } })
    );
    assert.equal(outside[3].state, 'warning');
    const unchecked = pipelineSteps(
      outcome({ ir_module: {}, translated_code: 'x', validation: { status: 'skipped', language_id: 'ts', message: '', syntax_valid: null, functional_valid: null, diagnostics: [] } })
    );
    assert.equal(unchecked[3].state, 'warning');
    assert.equal(unchecked[4].state, 'warning');
  });

  test('a refused target fails validation and the result', () => {
    const steps = pipelineSteps(
      outcome({ ir_module: {}, translated_code: 'x', validation: { status: 'failed', language_id: 'ts', message: '', syntax_valid: false, functional_valid: null, diagnostics: [] } })
    );
    assert.equal(steps[3].state, 'failed');
    assert.equal(steps[4].state, 'failed');
  });

  test('a blocked translation stops at generation, with the IR it produced', () => {
    const steps = pipelineSteps(outcome({ status: 'blocked', blocked: true, ir_module: {}, diagnostics: [diag('UNSUPPORTED_CONSTRUCT', 'error')] }));
    assert.deepEqual(steps.map((s) => s.state), ['done', 'warning', 'failed', 'skipped', 'failed']);
  });

  test('a syntax error stops the analysis', () => {
    const steps = pipelineSteps(outcome({ status: 'blocked', blocked: true, diagnostics: [diag('PARSE_ERROR', 'error')] }));
    assert.equal(steps[0].state, 'failed');
    assert.equal(steps[1].state, 'skipped');
  });

  test('an analysis alone does not claim a generation', () => {
    const steps = pipelineSteps(outcome({ ir_module: {} }), 'analyze');
    assert.equal(steps[2].state, 'skipped');
    assert.equal(steps[4].state, 'done');
  });

  test('an unavailable direction analyses nothing', () => {
    const steps = pipelineSteps(outcome({ status: 'unavailable' }));
    assert.equal(steps[0].state, 'skipped');
    assert.equal(steps[4].state, 'skipped');
  });
});

describe('explanations keep the engine’s words', () => {
  test('grouped by meaning, errors first, every message kept', () => {
    const items = [
      diag('SEMANTIC_DIFFERENCE', 'info', 'Division entière'),
      diag('UNSUPPORTED_CONSTRUCT', 'error', 'ClassDef'),
      diag('UNSUPPORTED_CONSTRUCT', 'error', 'AsyncFunctionDef'),
      diag('SOMETHING_NEW', 'warning', 'nouveau'),
    ];
    const groups = explainDiagnostics(items);
    assert.equal(groups[0].kind, 'unsupported');
    assert.equal(groups[0].items.length, 2);
    assert.equal(groups.at(-1)!.severity, 'info');
    assert.deepEqual(groups.flatMap((g) => g.items.map((d) => d.message)).sort(), items.map((d) => d.message).sort());
    const unknown = groups.find((g) => g.kind === 'other')!;
    assert.match(unknown.meaning, /sans interprétation/);
  });

  test('every warning code of the conformance catalogues reads as a difference or a type question', () => {
    const codes = new Set(
      matrix.flatMap((e) => e.verification?.constructs.flatMap((c) => c.warned) ?? [])
    );
    assert.ok(codes.size > 0);
    for (const code of codes) {
      const [group] = explainDiagnostics([diag(code, 'warning')]);
      assert.ok(['semantic', 'type'].includes(group.kind), `${code} → ${group.kind}`);
    }
  });

  test('no diagnostic, no explanation', () => {
    assert.deepEqual(explainDiagnostics([]), []);
  });
});

const job = (patch: Partial<TranslationJobRecord>): TranslationJobRecord => ({
  id: Math.random().toString(36),
  project_id: null,
  source_language: 'python',
  target_language: 'typescript',
  file_path: 'examples/a.py',
  status: 'completed',
  ai_enabled: 0,
  error_message: null,
  created_at: '2026-12-27T10:00:00.000Z',
  updated_at: '2026-12-27T10:00:00.000Z',
  ...patch,
});

describe('history', () => {
  const jobs = [
    job({ created_at: '2026-12-27T10:00:00.000Z' }),
    job({ status: 'blocked', file_path: 'examples/unsupported.py', created_at: '2026-12-27T11:00:00.000Z' }),
    job({ source_language: 'csharp', target_language: 'java', file_path: 'Notes.cs', created_at: '2026-12-20T09:00:00.000Z' }),
    job({ project_id: 'p1', file_path: 'src/main.py', created_at: '2026-12-26T09:00:00.000Z' }),
  ];

  test('filters combine, and the search reads language names too', () => {
    assert.equal(filterJobs(jobs, EMPTY_FILTER).length, 4);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, status: 'blocked' }).length, 1);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, direction: 'csharp->java' }).length, 1);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, origin: 'project' }).length, 1);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, origin: 'file' }).length, 3);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, query: 'C#' }).length, 1);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, query: 'UNSUPPORTED' }).length, 1);
    assert.equal(filterJobs(jobs, { ...EMPTY_FILTER, query: 'python', status: 'completed', origin: 'file' }).length, 1);
  });

  test('filter menus offer only what occurs', () => {
    assert.deepEqual(facets(jobs), { statuses: ['blocked', 'completed'], directions: ['csharp->java', 'python->typescript'] });
  });

  test('a timeline by day, most recent first', () => {
    const days = groupByDay(jobs);
    assert.equal(days[0].day, dayKey('2026-12-27T11:00:00.000Z'));
    assert.equal(days[0].jobs[0].status, 'blocked');
    assert.equal(days.reduce((n, d) => n + d.jobs.length, 0), jobs.length);
  });

  test('daily activity counts real entries only, with empty days at zero', () => {
    const days = dailyActivity(jobs, 14, new Date(2026, 11, 27, 18));
    assert.equal(days.length, 14);
    assert.equal(days.at(-1)!.day, '2026-12-27');
    assert.equal(days.reduce((n, d) => n + d.total, 0), jobs.filter((j) => dayKey(j.created_at) >= days[0].day).length);
    assert.ok(days.some((d) => d.total === 0));
  });
});

describe('chart geometry', () => {
  test('nodes on a circle, first at the top', () => {
    const placed = circleLayout(['a', 'b', 'c', 'd'], { x: 0, y: 0 }, 10);
    assert.ok(Math.abs(placed.get('a')!.y + 10) < 1e-9);
    assert.ok(Math.abs(placed.get('b')!.x - 10) < 1e-9);
  });

  test('a link and its reverse do not overlap', () => {
    const a = { x: 0, y: -100 };
    const b = { x: 100, y: 0 };
    const c = { x: 0, y: 0 };
    assert.notEqual(curvedLink(a, b, c, 10, 1), curvedLink(b, a, c, 10, -1).split(' ').reverse().join(' '));
    assert.match(curvedLink(a, b, c, 10, 1), /^M[-\d.]+ [-\d.]+ Q/);
  });

  test('ring arcs follow the values; nothing to draw gives nothing', () => {
    const arcs = ringArcs([{ id: 'a', value: 3 }, { id: 'b', value: 1 }, { id: 'z', value: 0 }], { x: 0, y: 0 }, 10, 5);
    assert.deepEqual(arcs.map((a) => a.id), ['a', 'b']);
    assert.deepEqual(ringArcs([], { x: 0, y: 0 }, 10, 5), []);
    assert.equal(ringArcs([{ id: 'only', value: 2 }], { x: 0, y: 0 }, 10, 5).length, 1);
  });
});

describe('discovery path, kept in the browser only', () => {
  test('a milestone counts once; three directions earn their own', () => {
    const once = withMilestone(EMPTY_PROGRESS, 'ir_seen');
    assert.equal(withMilestone(once, 'ir_seen'), once);
    let state = EMPTY_PROGRESS;
    for (const d of ['a->b', 'a->b', 'b->c']) state = withDirection(state, d);
    assert.equal(state.done.includes('three_directions'), false);
    state = withDirection(state, 'c->d');
    assert.equal(state.done.includes('three_directions'), true);
  });

  test('whatever is stored, only known milestones are read back', () => {
    assert.deepEqual(parseProgress('pas du json'), EMPTY_PROGRESS);
    assert.deepEqual(parseProgress(JSON.stringify({ done: ['ir_seen', 'points', 42], directions: ['a->b', 7] })), {
      done: ['ir_seen'],
      directions: ['a->b'],
    });
  });
});
