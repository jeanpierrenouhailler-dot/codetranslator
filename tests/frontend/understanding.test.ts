/**
 * Phase UI 2: what the "understand the code" screens derive from the engine, checked without a browser.
 * Correspondences, IR and lab results come from the real engine (python3 -m engine.cli), never from a copy.
 */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { describe, test } from 'node:test';
import type { CompatibilityEntry, DiagnosticItem, HealthResponse, TranslationOutcome } from '../../src/types/api.ts';
import type { MappingEntry, TranslationMapping } from '../../src/types/mapping.ts';
import type { DependencyGraphData } from '../../src/types/project.ts';
import { availableDirections, targetsOf } from '../../src/lib/compat.ts';
import { impactOf, needsOf, rolesOf } from '../../src/lib/impact.ts';
import {
  childrenOf,
  describe as describeNode,
  findByKey,
  hasChildren,
  inspectIr,
  irStats,
  KNOWN_IR_VERSION,
  pathTo,
  properties,
  rootNode,
  visibleChildren,
  type IrNode,
  type IrRaw,
} from '../../src/lib/irTree.ts';
import { LAB_EXAMPLES } from '../../src/lib/lab.ts';
import {
  diagnosticsOf,
  entriesAtTarget,
  entryAt,
  entryForDiagnostic,
  navigable,
  neighbour,
  relations,
  targetText,
  usableMapping,
} from '../../src/lib/mapping.ts';
import { EMPTY_PROGRESS, MILESTONES, nextMilestone, parseProgress, unnoticed, withHidden, withMilestone, withNoticed } from '../../src/lib/progress.ts';
import { sampleFor } from '../../src/lib/samples.ts';
import {
  aiAvailability,
  PROVENANCE_LABEL,
  understandDiagnostic,
  understandDirection,
  understandIrNode,
  understandTransformation,
  type Understanding,
} from '../../src/lib/understand.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');

function cli<T>(action: string, payload: unknown = {}): { status: number; body: T } {
  const run = spawnSync('python3', ['-m', 'engine.cli', action], { cwd: ROOT, input: JSON.stringify(payload), encoding: 'utf-8', timeout: 120_000 });
  assert.equal(run.status, 0, run.stderr);
  const reply = JSON.parse(run.stdout) as { http_status: number; body: T };
  return { status: reply.http_status, body: reply.body };
}

interface Request {
  source_language: string;
  target_language: string;
  file_path: string;
  content: string;
}

const translate = (r: Request) => cli<TranslationOutcome>('translate', { ...r, use_ai: false }).body;

/** Many translations in one Python process, as `engine.cli translate` makes them (one process each would be slow). */
const BATCH = `
import json, sys
from engine.core import TranslationEngine
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
engine = TranslationEngine(create_default_registry())
out = []
for r in json.load(sys.stdin):
    req = TranslationRequest(source_language=r["source_language"], target_language=r["target_language"], file_path=r["file_path"], content=r["content"], use_ai=False)
    out.append(engine.preview_translation(req).to_dict())
json.dump(out, sys.stdout)
`;
function translateAll(requests: Request[]): TranslationOutcome[] {
  const run = spawnSync('python3', ['-c', BATCH], { cwd: ROOT, input: JSON.stringify(requests), encoding: 'utf-8', timeout: 600_000, maxBuffer: 256 * 1024 * 1024 });
  assert.equal(run.status, 0, run.stderr);
  return JSON.parse(run.stdout) as TranslationOutcome[];
}
const mapping = (r: Request) => cli<TranslationMapping>('translation_mapping', r);

const matrix = cli<{ matrix: CompatibilityEntry[] }>('compatibility').body.matrix;
const directions = availableDirections(matrix);

function sampleRequest(source: string, target: string): Request {
  const sample = sampleFor(source, target);
  assert.ok(sample, `${source}->${target} sans exemple`);
  return { source_language: source, target_language: target, file_path: sample.path, content: sample.code };
}

function lineCount(code: string): number {
  return code.split('\n').length;
}

function allSentences(u: Understanding) {
  return u.sections.flatMap((s) => s.items);
}

// One real translation and its correspondences, shared by the tests below.
const PY_TS = sampleRequest('python', 'typescript');
const pyTsOutcome = translate(PY_TS);
const pyTsMapping = mapping(PY_TS).body;

describe('correspondences source → target, from the engine', () => {
  test('every available direction gives correspondences on the very code it translated', () => {
    assert.ok(directions.length >= 18);
    for (const d of directions) {
      const request = sampleRequest(d.source, d.target);
      const outcome = translate(request);
      const { status, body } = mapping(request);
      assert.equal(status, 200, `${d.source}->${d.target}`);
      assert.equal(body.contract, 'translation-mapping');
      assert.equal(body.translated_code, outcome.translated_code, `${d.source}->${d.target}: autre code que la traduction`);
      assert.equal(body.status, 'available', `${d.source}->${d.target}: ${body.reason}`);
      const usable = usableMapping(body, outcome.translated_code);
      assert.ok(usable.ok);
      const code = outcome.translated_code ?? '';
      const max = lineCount(code);
      const ids = new Set(JSON.stringify(outcome.ir_module).match(/"id":\s*"[^"]+"/g)?.map((m) => m.split('"')[3]));
      for (const e of body.entries) {
        assert.ok(ids.has(e.ir_id), `${d.source}->${d.target}: id ${e.ir_id} absent de l’IR`);
        if (e.state === 'unavailable') assert.equal(e.targets.length, 0);
        if (e.state === 'exact') assert.equal(e.targets.length, 1);
        if (e.state === 'multiple') assert.ok(e.targets.length >= 2);
        for (const t of e.targets) {
          assert.ok(t.start_line >= 1 && t.end_line <= max && t.start_line <= t.end_line, `${d.source}->${d.target}: cible hors du code`);
          assert.ok(targetText(code, t).trim().length > 0, `${d.source}->${d.target}: cible vide`);
        }
      }
      assert.ok(navigable(body.entries).length > 0, `${d.source}->${d.target}: rien à parcourir`);
    }
  });

  test('exact: a function of the source is found in the target, and a click on it selects it', () => {
    assert.equal(pyTsMapping.status, 'available');
    const order = navigable(pyTsMapping.entries);
    const fn = order.find((e) => e.node_type === 'function' && e.state === 'exact');
    assert.ok(fn?.source);
    assert.equal(entryAt(order, fn.source.start.line, fn.source.start.column)?.node_type, 'function');
    const code = pyTsOutcome.translated_code ?? '';
    assert.ok(targetText(code, fn.targets[0]).includes(fn.name ?? '\u0000'), 'le nom de la fonction est dans sa cible');
    assert.ok(entriesAtTarget(order, fn.targets[0].start_line).some((e) => e.ir_id === fn.ir_id));
  });

  test('partial: a part the target drops points only at its enclosing part', () => {
    const request = sampleRequest('c', 'rust');
    const body = mapping(request).body;
    const partial = body.entries.filter((e) => e.state === 'partial');
    assert.ok(partial.length >= 1, 'c->rust a une correspondance partielle (return 0 du main)');
    const byId = new Map(body.entries.map((e) => [e.ir_id, e]));
    for (const p of partial) {
      let parent = p.parent ? byId.get(p.parent) : undefined;
      while (parent && parent.state !== 'exact') parent = parent.parent ? byId.get(parent.parent) : undefined;
      assert.ok(parent, 'une partie partielle a un parent situé');
      const [range] = p.targets;
      const [outer] = parent.targets;
      assert.ok(range.start_line >= outer.start_line && range.end_line <= outer.end_line);
      // A click in the target never selects a partial part: it is not pinned there.
      const order = navigable(body.entries);
      assert.ok(!entriesAtTarget(order, range.start_line).some((e) => e.ir_id === p.ir_id));
    }
  });

  test('multiple: an element produced at several places keeps all of them', () => {
    const body = mapping(sampleRequest('csharp', 'java')).body;
    const multiple = body.entries.filter((e) => e.state === 'multiple');
    assert.ok(multiple.length >= 1);
    for (const m of multiple) {
      const starts = new Set(m.targets.map((t) => t.start_line));
      assert.ok(starts.size >= 2, 'plusieurs places distinctes');
    }
  });

  test('absent: nothing is placed by line number, and the explanation says it', () => {
    const order = navigable(pyTsMapping.entries);
    const lines = PY_TS.content.split('\n');
    const blank = lines.findIndex((l, i) => l.trim() === '' && !order.some((e) => e.source && e.source.start.line <= i + 1 && e.source.end.line >= i + 1));
    assert.ok(blank >= 0);
    assert.equal(entryAt(order, blank + 1, 1), null);
    const none = understandTransformation({
      entry: null,
      fragments: [],
      sourceCode: PY_TS.content,
      targetCode: pyTsOutcome.translated_code ?? '',
      sourceLanguage: 'python',
      targetLanguage: 'typescript',
      diagnostics: [],
    });
    assert.equal(none.certainty, 'none');
    const unavailable: MappingEntry = { ...order[0], state: 'unavailable', targets: [] };
    assert.deepEqual(entriesAtTarget([unavailable], 1), []);
  });

  test('synchronized navigation steps through every element, in source order', () => {
    const order = navigable(pyTsMapping.entries);
    const seen: string[] = [];
    let current = neighbour(order, null, 1);
    while (current) {
      seen.push(current.ir_id);
      current = neighbour(order, current.ir_id, 1);
    }
    assert.equal(seen.length, order.length);
    assert.equal(neighbour(order, null, -1)?.ir_id, order[order.length - 1].ir_id);
    for (let i = 1; i < order.length; i++) assert.ok(order[i - 1].source!.start.line <= order[i].source!.start.line);
    const fn = order.find((e) => e.node_type === 'function')!;
    const { children, parent } = relations(fn, pyTsMapping.entries, order);
    assert.equal(parent, null);
    assert.ok(children.every((c) => c.source!.start.line >= fn.source!.start.line && c.source!.end.line <= fn.source!.end.line));
  });

  test('correspondences of another code are refused, as is an unknown contract', () => {
    assert.equal(usableMapping(pyTsMapping, `${pyTsOutcome.translated_code}\n// modifié`).ok, false);
    const stale = usableMapping(pyTsMapping, 'autre');
    assert.ok(!stale.ok && stale.state === 'stale');
    const foreign = usableMapping({ ...pyTsMapping, version: '2.0.0' }, pyTsOutcome.translated_code);
    assert.ok(!foreign.ok && foreign.state === 'error');
    assert.equal(usableMapping(null, 'x').ok, false);
    const notTranslated = mapping({ ...PY_TS, content: 'class Service:\n    async def run(self):\n        return 42\n' });
    assert.equal(notTranslated.body.status, 'not_translated');
    const refused = usableMapping(notTranslated.body, null);
    assert.ok(!refused.ok && refused.state === 'not_translated');
  });

  test('a diagnostic with a location leads to the element that holds it', () => {
    const order = navigable(pyTsMapping.entries);
    const located = pyTsOutcome.diagnostics.filter((d) => d.location);
    for (const d of located) {
      const e = entryForDiagnostic(order, d);
      if (e) assert.ok(diagnosticsOf(e, located).includes(d));
    }
    assert.equal(entryForDiagnostic(order, { ...pyTsOutcome.diagnostics[0], location: undefined } as DiagnosticItem), null);
  });
});

describe('IR explorer, on the real IR', () => {
  const ir = pyTsOutcome.ir_module as IrRaw;

  test('the IR of the engine is recognised, with its version', () => {
    const inspected = inspectIr(ir);
    assert.ok(inspected.state === 'ok' && inspected.version === KNOWN_IR_VERSION && inspected.known);
  });

  test('every node shown is a node of the document, with its id and location', () => {
    const json = JSON.stringify(ir);
    const queue: IrNode[] = [rootNode(ir)];
    let count = 0;
    while (queue.length) {
      const node = queue.shift()!;
      count++;
      assert.ok(node.id && json.includes(`"${node.id}"`), 'identifiant réel');
      if (node.location) assert.ok(node.location.start.line >= 1);
      queue.push(...childrenOf(node));
    }
    assert.equal(count, irStats(ir).total);
  });

  test('levels hide detail without inventing nodes', () => {
    const root = rootNode(ir);
    const fn = visibleChildren(root, 'structured').find((n) => n.type === 'function');
    assert.ok(fn);
    const expert = new Set(childrenOf(fn).map((c) => c.id));
    for (const level of ['simple', 'structured'] as const) {
      for (const c of visibleChildren(fn, level)) {
        // A child is either a direct child or, in the simple view, a statement inside a wrapper.
        assert.ok(expert.has(c.id) || JSON.stringify(fn.raw).includes(`"${c.id}"`));
      }
    }
    assert.ok(visibleChildren(fn, 'simple').every((c) => c.type !== 'parameter' && c.type !== 'expression'));
    assert.ok(childrenOf(fn).some((c) => c.type === 'parameter'));
    assert.ok(hasChildren(fn, 'expert'));
    assert.ok(describeNode(fn, 'simple').length > 0);
    assert.ok(properties(fn).some(([k]) => k === 'name'));
  });

  test('a node is found again by its id and its path', () => {
    const fn = visibleChildren(rootNode(ir), 'structured').find((n) => n.type === 'function')!;
    const keys = pathTo(ir, fn.id ?? '');
    assert.ok(keys && keys.length >= 2);
    assert.equal(findByKey(ir, keys[keys.length - 1])?.id, fn.id);
    assert.ok(fn.id);
    assert.equal(pathTo(ir, 'inexistant'), null);
    const entry = pyTsMapping.entries.find((e) => e.ir_id === fn.id) ?? null;
    const u = understandIrNode(fn, 'structured', entry, KNOWN_IR_VERSION);
    assert.ok(allSentences(u).some((s) => s.text.includes(fn.id ?? '\u0000') || s.provenance === 'engine'));
  });

  test('an empty IR and an unknown document are said, not drawn', () => {
    assert.equal(inspectIr({ ...ir, functions: [], statements: [], imports: [], variables: [], constants: [], classes: [], types: [], dependencies: [], entry_statements: [] }).state, 'empty');
    assert.equal(inspectIr({ hello: 1 }).state, 'unknown');
    assert.equal(inspectIr(null).state, 'unknown');
    const future = inspectIr({ ...ir, schema_version: '9.0.0' });
    assert.ok(future.state === 'ok' && !future.known);
  });

  test('a large tree is counted and walked without recursion limits', () => {
    const statements = Array.from({ length: 5000 }, (_, i) => ({ id: `s${i}`, kind: 'expression', location: { start: { line: i + 1, column: 1 }, end: { line: i + 1, column: 2 } } }));
    const big = { ...ir, id: 'big', statements };
    const root = rootNode(big);
    assert.equal(childrenOf(root).filter((c) => c.role === 'statements').length, 5000);
    assert.ok(irStats(big).total >= 5001);
    assert.ok(pathTo(big, 's4999'));
  });
});

describe('contextual explanations: provenance first', () => {
  test('a transformation tells what the engine did and where it comes from', () => {
    const order = navigable(pyTsMapping.entries);
    const fn = order.find((e) => e.node_type === 'function' && e.state === 'exact')!;
    const u = understandTransformation({
      entry: fn,
      fragments: relations(fn, pyTsMapping.entries, order).fragments,
      sourceCode: PY_TS.content,
      targetCode: pyTsOutcome.translated_code ?? '',
      sourceLanguage: 'python',
      targetLanguage: 'typescript',
      diagnostics: pyTsOutcome.diagnostics,
      validation: pyTsOutcome.validation,
    });
    assert.equal(u.category, 'transformation');
    const sentences = allSentences(u);
    assert.ok(sentences.length > 0);
    for (const s of sentences) assert.ok(s.provenance in PROVENANCE_LABEL);
    assert.ok(sentences.some((s) => s.provenance === 'engine'));
    assert.ok(!sentences.some((s) => s.provenance === 'ai'), 'aucune IA dans une explication déterministe');
    // A successful syntax check is never presented as proof of the same behaviour.
    assert.ok(!sentences.some((s) => /équivalen(t|ce) prouvée|comportement identique garanti/i.test(s.text)));
  });

  test('a diagnostic is explained with what the engine said, its alternative only if documented', () => {
    const blocked = translate({ ...PY_TS, content: 'class Service:\n    async def run(self):\n        return 42\n' });
    const d = blocked.diagnostics.find((x) => x.severity === 'error' || x.severity === 'fatal')!;
    const u = understandDiagnostic(d, 'python', 'typescript');
    assert.ok(allSentences(u).some((s) => s.provenance === 'engine' && s.text.includes(d.message)));
    const withoutHint = understandDiagnostic({ ...d, hint: undefined } as DiagnosticItem, 'python', 'typescript');
    assert.ok(!allSentences(withoutHint).some((s) => /alternative/i.test(s.text) && s.provenance !== 'pedagogy' && s.provenance !== 'engine'));
  });

  test('a direction is explained from the matrix only', () => {
    const entry = matrix.find((e) => e.source === 'python' && e.target === 'typescript')!;
    const u = understandDirection(entry);
    assert.ok(allSentences(u).some((s) => s.provenance === 'engine' || s.provenance === 'verified'));
  });

  test('the AI never proposes from the panel, and says why', () => {
    const base = { status: 'ok', service: 'x', engine_version: '1', ir_schema_version: '0.3.0', phase: 'x', persistence: { engine: 'sqlite', ready: true, projects_count: 0, jobs_count: 0 } };
    assert.match(aiAvailability(null).text, /inconnu/);
    assert.match(aiAvailability({ ...base, ai_enabled: false, ai_provider: 'none' } as HealthResponse).text, /désactivée/);
    const on = aiAvailability({ ...base, ai_enabled: true, ai_provider: 'ollama' } as HealthResponse);
    assert.match(on.text, /accord/);
    assert.equal(on.provenance, 'ai');
  });
});

describe('laboratory: demonstrations checked against the real engine', () => {
  test('each example names its goal, its level, and a target its source really has', () => {
    const ids = new Set<string>();
    for (const e of LAB_EXAMPLES) {
      assert.ok(!ids.has(e.id));
      ids.add(e.id);
      assert.ok(e.title && e.objective && e.explanation && e.code);
      assert.ok(targetsOf(matrix, e.source).includes(e.defaultTarget), `${e.id}: cible par défaut indisponible`);
      assert.ok(e.path.startsWith('laboratoire/'));
    }
    for (const topic of ['variables', 'types', 'fonctions', 'paramètres', 'conditions', 'boucles', 'tableaux', 'dictionnaires', 'opérations', 'retours']) {
      assert.ok(LAB_EXAMPLES.some((e) => e.topic === topic), `thème ${topic} absent`);
    }
  });

  test('what each example says about the engine is what the engine does, for every target', () => {
    const cases = LAB_EXAMPLES.flatMap((e) => {
      assert.deepEqual(Object.keys(e.expected).sort(), [...targetsOf(matrix, e.source)].sort(), `${e.id}: toutes les cibles disponibles`);
      return Object.entries(e.expected).map(([target, expected]) => ({ e, target, expected }));
    });
    const outcomes = translateAll(cases.map(({ e, target }) => ({ source_language: e.source, target_language: target, file_path: e.path, content: e.code })));
    assert.equal(outcomes.length, cases.length);
    cases.forEach(({ e, target, expected }, i) => {
      const outcome = outcomes[i];
      const codes = [...new Set(outcome.diagnostics.filter((d) => ['warning', 'error', 'fatal'].includes(d.severity)).map((d) => d.code))].sort();
      assert.equal(outcome.status, expected.status, `${e.id} → ${target}`);
      assert.deepEqual(codes, expected.codes, `${e.id} → ${target}`);
      if (expected.status === 'completed') {
        assert.ok(outcome.translated_code);
        assert.notEqual(outcome.validation?.syntax_valid, false, `${e.id} → ${target}: code cible refusé`);
      } else {
        assert.ok(e.refused, `${e.id} → ${target}: un refus doit être annoncé comme tel`);
        assert.equal(outcome.translated_code ?? null, null);
        assert.ok(outcome.diagnostics.some((d) => d.severity === 'error' || d.severity === 'fatal'));
      }
    });
  });

  test('an edited example gets the engine’s answer, not the recorded one', () => {
    const e = LAB_EXAMPLES.find((x) => x.id === 'boucles')!;
    const edited = translate({ source_language: 'python', target_language: 'typescript', file_path: e.path, content: `${e.code}\nclass X:\n    async def f(self):\n        return 1\n` });
    assert.equal(outcome(edited), 'blocked');
    function outcome(o: TranslationOutcome) {
      return o.status;
    }
  });

  test('the new screens never run code in the browser', () => {
    const files = [
      'src/lib/lab.ts',
      'src/lib/mapping.ts',
      'src/lib/irTree.ts',
      'src/lib/understand.ts',
      'src/lib/impact.ts',
      'src/views/LabView.tsx',
      'src/components/TranslationInsight.tsx',
      'src/components/IRExplorer.tsx',
      'src/components/Understand.tsx',
      'src/components/ProjectFileInsight.tsx',
      'src/components/DiscoveryNote.tsx',
    ];
    for (const f of files) {
      const text = fs.readFileSync(path.join(ROOT, f), 'utf-8');
      assert.doesNotMatch(text, /\beval\s*\(|new\s+Function\s*\(|dangerouslySetInnerHTML/, f);
    }
  });
});

describe('project exploration from the import graph', () => {
  const edge = (source: string, target: string, kind: 'internal' | 'unresolved' | 'stdlib' = 'internal') => ({ source, target, kind, specifier: target, line: 1, symbols: [] as string[], import_kind: 'namespace' });
  const graph = {
    nodes: ['main.py', 'a.py', 'b.py', 'c.py', 'lonely.py', 'odd.py'].map((id) => ({ id, kind: 'module', in_cycle: false, entry_point: id === 'main.py', unused: id === 'lonely.py', test: false })),
    edges: [edge('main.py', 'a.py'), edge('a.py', 'b.py'), edge('b.py', 'c.py'), edge('main.py', 'math', 'stdlib'), edge('odd.py', 'mystere', 'unresolved')],
    cycles: [],
    order: ['c.py', 'b.py', 'a.py', 'main.py', 'lonely.py', 'odd.py'],
    unresolved: [edge('odd.py', 'mystere', 'unresolved')],
    entry_points: [{ path: 'main.py', reason: 'Script de pyproject.toml' }],
    unused_certainty: 'established',
  } as unknown as DependencyGraphData;

  test('direct, indirect and unknown relations are told apart', () => {
    const impact = impactOf(graph, 'c.py');
    assert.deepEqual(impact.direct, ['b.py']);
    assert.deepEqual(impact.indirect.map((r) => [r.id, r.depth, r.via]), [['a.py', 2, 'b.py'], ['main.py', 3, 'a.py']]);
    assert.deepEqual(impact.unknown, ['odd.py']);
    const needs = needsOf(graph, 'main.py');
    assert.deepEqual(needs.direct, ['a.py']);
    assert.deepEqual(needs.indirect.map((r) => r.id), ['b.py', 'c.py']);
    assert.equal(needs.external[0].target, 'math');
  });

  test('roles come from the analysis, and a file with no data says so', () => {
    assert.ok(rolesOf(graph, undefined, 'main.py').some((r) => r.label === 'Point d’entrée'));
    assert.ok(rolesOf(graph, undefined, 'lonely.py').some((r) => r.label === 'Importé par aucun module'));
    assert.deepEqual(impactOf(graph, 'absent.py'), { direct: [], indirect: [], unknown: ['odd.py'] });
  });

  test('a cycle and a large project are walked once per file', () => {
    const n = 3000;
    const nodes = Array.from({ length: n }, (_, i) => ({ id: `m${i}.py`, kind: 'module' }));
    const edges = nodes.map((_, i) => edge(`m${i}.py`, `m${(i + 1) % n}.py`));
    const big = { ...graph, nodes, edges, unresolved: [], cycles: [] } as unknown as DependencyGraphData;
    const impact = impactOf(big, 'm0.py');
    assert.equal(impact.direct.length + impact.indirect.length, n - 1);
    assert.equal(new Set(impact.indirect.map((r) => r.id)).size, impact.indirect.length);
  });
});

describe('discovery path: optional, local, never a score', () => {
  test('hidden path, new discoveries and the next suggestion', () => {
    let state = withMilestone(EMPTY_PROGRESS, 'comparison_seen');
    assert.deepEqual(unnoticed(state), ['comparison_seen']);
    state = withNoticed(state, 'comparison_seen');
    assert.deepEqual(unnoticed(state), []);
    state = withMilestone(state, 'lab_tried');
    assert.deepEqual(unnoticed(withHidden(state, true)), [], 'rien n’est annoncé quand le parcours est masqué');
    assert.equal(nextMilestone(state)?.id, MILESTONES.find((m) => !state.done.includes(m.id))?.id);
    const stored = parseProgress(JSON.stringify({ done: ['lab_tried', 'points'], directions: [], hidden: true, noticed: ['lab_tried', 'score'] }));
    assert.deepEqual(stored, { done: ['lab_tried'], directions: [], hidden: true, noticed: ['lab_tried'] });
    for (const m of MILESTONES) assert.doesNotMatch(`${m.title} ${m.hint}`, /points?\b|classement|score|niveau \d/i);
  });
});
