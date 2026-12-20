// Guest program (TypeScript side). Same protocol as harness.py: keep both in step.
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';

const LIMIT = 10_000;
const out = fs.openSync('/out/result', 'a');
const emit = (event) => fs.writeSync(out, JSON.stringify(event) + '\n');
const hex = (n) => (n < 0 ? '-0x' + (-BigInt(n)).toString(16) : '0x' + BigInt(n).toString(16));

function encode(value, depth = 0) {
  if (value === null) return { t: 'null' };
  if (value === undefined) return { t: 'null', undefined: true };
  if (typeof value === 'boolean') return { t: 'bool', v: value };
  if (typeof value === 'bigint') return { t: 'int', v: hex(value) };
  if (typeof value === 'number') {
    if (Number.isInteger(value) && !Object.is(value, -0)) return { t: 'int', v: hex(value) };
    return { t: 'float', v: Object.is(value, -0) ? '-0.0' : String(value) };
  }
  if (typeof value === 'string' && value.length <= LIMIT) return { t: 'string', v: value };
  if (Array.isArray(value) && value.length <= LIMIT && depth < 20) {
    return { t: 'array', v: Array.from(value, (v) => encode(v, depth + 1)) };
  }
  if (typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype && depth < 20) {
    return { t: 'object', v: Object.fromEntries(Object.entries(value).map(([k, v]) => [k, encode(v, depth + 1)])) };
  }
  return { t: 'opaque', v: typeof value === 'object' ? (value.constructor?.name ?? 'object') : typeof value };
}

const load = (path) => import(pathToFileURL(`${process.cwd()}/${path}`).href);
const error = (e) =>
  e instanceof Error ? { name: e.name, message: String(e.message).slice(0, LIMIT) } : { name: typeof e, message: String(e).slice(0, LIMIT) };

async function calls(plan) {
  let printed = '';
  const write = process.stdout.write;
  for (const item of plan.cases) {
    emit({ id: item.id, state: 'start' });
    printed = '';
    process.stdout.write = (chunk) => ((printed += String(chunk)), true);
    const result = {};
    try {
      const fn = (await load(item.module))[item.function];
      if (typeof fn !== 'function') throw new Error(`Fonction ${item.function} non exportée`);
      printed = '';
      try {
        result.value = encode(fn(...item.args));
      } catch (e) {
        result.error = error(e);
      }
    } catch (e) {
      emit({ id: item.id, state: 'unavailable', error: error(e) });
      continue;
    } finally {
      process.stdout.write = write;
    }
    emit({ id: item.id, state: 'done', stdout: printed.slice(0, LIMIT), args_after: item.args.map((a) => encode(a)), ...result });
  }
}

async function tests(plan) {
  for (const { key, module } of plan.modules) {
    let loaded;
    try {
      loaded = await load(module);
    } catch (e) {
      emit({ id: key, state: 'unavailable', error: error(e) });
      continue;
    }
    for (const [name, fn] of Object.entries(loaded)) {
      if (typeof fn !== 'function' || !name.toLowerCase().startsWith('test')) continue;
      const id = `${key}::${name}`;
      if (fn.length > 0) {
        emit({ id, state: 'unsupported', message: 'Test avec paramètres non pris en charge.' });
        continue;
      }
      emit({ id, state: 'start' });
      try {
        await fn();
        emit({ id, state: 'passed', message: '' });
      } catch (e) {
        emit({ id, state: 'failed', message: String(e).slice(0, LIMIT) });
      }
    }
  }
}

const plan = JSON.parse(fs.readFileSync('/opt/ct/plan.json', 'utf-8'));
await { calls, tests }[process.argv[2]](plan);
emit({ id: '', state: 'end' });
process.exit(0);
