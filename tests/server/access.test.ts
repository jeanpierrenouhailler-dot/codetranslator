/** Attacks on the real local server: who may talk to it, and what it serves. */
import assert from 'node:assert/strict';
import { type ChildProcess, spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { after, before, describe, test } from 'node:test';
import { readAccessConfig } from '../../server/access.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');
const TOKEN = 'jeton-de-test-0123456789abcdef';

interface Reply {
  status: number;
  type: string;
  headers: http.IncomingHttpHeaders;
  body: string;
}

/** Plain HTTP client: fetch() would normalize the paths and refuse to set Host. */
function request(port: number, target: string, options: { method?: string; headers?: Record<string, string>; body?: string; address?: string } = {}): Promise<Reply> {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: options.address ?? '127.0.0.1', port, path: target, method: options.method ?? 'GET', headers: options.headers, agent: false },
      (res) => {
        let body = '';
        res.setEncoding('utf-8');
        res.on('data', (chunk: string) => (body += chunk));
        res.on('end', () => resolve({ status: res.statusCode ?? 0, type: res.headers['content-type'] ?? '', headers: res.headers, body }));
      }
    );
    req.on('error', reject);
    req.end(options.body);
  });
}

function freePort(): Promise<number> {
  return new Promise((resolve) => {
    const probe = net.createServer().listen(0, '127.0.0.1', () => {
      const { port } = probe.address() as net.AddressInfo;
      probe.close(() => resolve(port));
    });
  });
}

async function startServer(env: Record<string, string> = {}): Promise<{ port: number; stop: () => Promise<void> }> {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-server-'));
  const port = await freePort();
  const child: ChildProcess = spawn(process.execPath, ['--import', 'tsx', 'server.ts'], {
    cwd: ROOT,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      PORT: String(port),
      DISABLE_HMR: 'true',
      CODETRANSLATOR_HOST: '',
      CODETRANSLATOR_DB_PATH: path.join(folder, 'test.sqlite'),
      CODETRANSLATOR_WORKSPACE: path.join(folder, 'workspaces'),
      ...env,
    },
  });
  let log = '';
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`Serveur non démarré : ${log}`)), 60_000);
    const read = (chunk: Buffer) => {
      log += chunk.toString();
      if (log.includes(`http://localhost:${port}`)) {
        clearTimeout(timer);
        resolve();
      }
    };
    child.stdout?.on('data', read);
    child.stderr?.on('data', read);
    child.on('exit', () => reject(new Error(`Serveur arrêté : ${log}`)));
  });
  return {
    port,
    stop: async () => {
      const closed = new Promise((resolve) => child.once('close', resolve));
      child.removeAllListeners('exit');
      child.kill('SIGTERM');
      await closed;
      fs.rmSync(folder, { recursive: true, force: true });
    },
  };
}

const lanAddress = Object.values(os.networkInterfaces())
  .flat()
  .find((item) => item && item.family === 'IPv4' && !item.internal)?.address;

describe('configuration', () => {
  test('local address by default, without a token', () => {
    assert.deepEqual(readAccessConfig({}), { host: '127.0.0.1', token: null });
    assert.equal(readAccessConfig({ CODETRANSLATOR_HOST: ' ' }).host, '127.0.0.1');
    assert.equal(readAccessConfig({ CODETRANSLATOR_HOST: 'localhost' }).token, null);
  });

  test('a wider address always has a token', () => {
    for (const host of ['0.0.0.0', '::', '192.168.1.10', '127.evil.example']) {
      const first = readAccessConfig({ CODETRANSLATOR_HOST: host }).token;
      assert.ok(first && first.length >= 32, host);
      assert.notEqual(first, readAccessConfig({ CODETRANSLATOR_HOST: host }).token);
    }
    assert.throws(() => readAccessConfig({ CODETRANSLATOR_HOST: '0.0.0.0', CODETRANSLATOR_ACCESS_TOKEN: 'court' }));
  });
});

describe('default server', () => {
  let port = 0;
  let stop = async () => {};
  before(async () => ({ port, stop } = await startServer()));
  after(() => stop());

  test('serves the application to this computer', async () => {
    assert.equal((await request(port, '/')).status, 200);
    assert.match((await request(port, '/src/main.tsx')).type, /javascript/);
    const api = await request(port, '/api/v1/projects');
    assert.deepEqual([api.status, JSON.parse(api.body)], [200, { projects: [] }]);
    assert.equal(api.headers['access-control-allow-origin'], undefined);
  });

  test('is not reachable from the network', { skip: lanAddress ? false : 'aucune interface réseau' }, async () => {
    await assert.rejects(request(port, '/api/v1/projects', { address: lanAddress }), /ECONNREFUSED/);
  });

  test('refuses other sites and hostile names', async () => {
    const payload = JSON.stringify({ name: 'x', root_path: 'x' });
    const json = { 'Content-Type': 'application/json' };
    for (const headers of [
      { Host: 'evil.example' },
      { Host: `evil.example:${port}` },
      { Origin: 'https://evil.example' },
      { Origin: 'null' },
      { Origin: 'http://localhost:1' },
      { 'X-Forwarded-For': '10.0.0.1' },
    ] as Array<Record<string, string>>) {
      const reply = await request(port, '/api/v1/projects', { method: 'POST', headers: { ...json, ...headers }, body: payload });
      assert.equal(reply.status, 403, JSON.stringify(headers));
    }
    assert.equal((await request(port, '/', { headers: { Host: 'evil.example' } })).status, 403);
    assert.deepEqual(JSON.parse((await request(port, '/api/v1/projects')).body), { projects: [] });
  });

  test('never serves the database, the projects or the sources of the server', async () => {
    for (const target of [
      '/data/codetranslator.sqlite',
      '/data/workspaces/x/source/page.html',
      '/server.ts',
      '/package.json',
      '/%64ata/codetranslator.sqlite',
      '/src/../server.ts',
      '/src/%2e%2e/server.ts',
      '/src/main.tsx/../../server.ts',
      `/@fs${ROOT}/server.ts`,
      `/@fs${ROOT}/package.json?raw`,
      '/@fs/etc/passwd',
    ]) {
      const reply = await request(port, target);
      assert.ok([403, 404].includes(reply.status), `${target} → ${reply.status}`);
    }
  });

  test('answers 4xx to malformed, invalid and oversized requests', async () => {
    const post = (target: string, body: string) =>
      request(port, target, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
    assert.equal((await post('/api/v1/translation/preview', '{bad')).status, 400);
    assert.equal((await post('/api/v1/translation/preview', '{}')).status, 422);
    assert.equal((await post('/api/v1/translation/preview', JSON.stringify({ content: 'x'.repeat(1_100_000) }))).status, 413);
    const escaped = await post(
      '/api/v1/translation/preview',
      JSON.stringify({ source_language: 'python', target_language: 'typescript', file_path: '../../x.py', content: 'x = 1\n' })
    );
    assert.deepEqual([escaped.status, JSON.parse(escaped.body).code], [400, 'PATH_SECURITY_ERROR']);
    assert.equal((await request(port, '/api/v1/projects/..%2f..%2fetc/overview')).status, 404);
  });

  test('gives source → target correspondences without writing history (Phase UI 2)', async () => {
    const post = (target: string, body: unknown) =>
      request(port, target, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const before = JSON.parse((await request(port, '/api/v1/history')).body);
    const program = { source_language: 'python', target_language: 'typescript', file_path: 'demo.py', content: 'def carre(x: int) -> int:\n    return x * x\n' };
    const reply = await post('/api/v1/translation/mapping', program);
    assert.equal(reply.status, 200);
    const body = JSON.parse(reply.body);
    assert.deepEqual([body.contract, body.version, body.status], ['translation-mapping', '1.0.0', 'available']);
    assert.ok(body.entries.some((e: { node_type: string; state: string }) => e.node_type === 'function' && e.state === 'exact'));
    assert.deepEqual(JSON.parse((await request(port, '/api/v1/history')).body), before);
    assert.equal((await post('/api/v1/translation/mapping', { ...program, target_language: 'kotlin' })).status, 501);
    assert.equal((await post('/api/v1/translation/mapping', {})).status, 422);
    const escaped = await post('/api/v1/translation/mapping', { ...program, file_path: '../../x.py' });
    assert.deepEqual([escaped.status, JSON.parse(escaped.body).code], [400, 'PATH_SECURITY_ERROR']);
  });
});

describe('explicit exposure', { skip: lanAddress ? false : 'aucune interface réseau' }, () => {
  let port = 0;
  let stop = async () => {};
  const remote = (target: string, headers: Record<string, string> = {}, method = 'GET', body?: string) =>
    request(port, target, { address: lanAddress, headers, method, body });
  before(async () => ({ port, stop } = await startServer({ CODETRANSLATOR_HOST: '0.0.0.0', CODETRANSLATOR_ACCESS_TOKEN: TOKEN })));
  after(() => stop());

  test('requires the token for the pages and the API', async () => {
    for (const target of ['/', '/api/v1/projects', '/src/main.tsx', '/?token=faux']) {
      assert.equal((await remote(target)).status, 401, target);
    }
    assert.equal((await remote('/api/v1/projects', { Authorization: 'Bearer faux' })).status, 401);
    assert.equal((await remote('/api/v1/projects', { Authorization: `Bearer ${TOKEN}` })).status, 200);
  });

  test('turns the link into a cookie that scripts cannot read', async () => {
    const reply = await remote(`/?token=${TOKEN}`);
    assert.deepEqual([reply.status, reply.headers.location], [303, '/']);
    const cookie = String(reply.headers['set-cookie']);
    assert.match(cookie, /HttpOnly/);
    assert.match(cookie, /SameSite=Strict/);
    assert.equal((await remote('/api/v1/projects', { Cookie: cookie.split(';')[0] })).status, 200);
  });

  test('keeps folders and execution for the local user', async () => {
    const headers = { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' };
    const folder = await remote('/api/v1/projects/import', headers, 'POST', JSON.stringify({ kind: 'local', path: '/tmp' }));
    assert.deepEqual([folder.status, JSON.parse(folder.body).code], [403, 'LOCAL_ONLY']);
    const run = await remote('/api/v1/validation/snippet', headers, 'POST', JSON.stringify({ confirm_execution: true }));
    assert.equal(run.status, 403);
  });
});
