/** Update check (server/updates.ts), without the network: GitHub is replaced by a fake fetch. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { describe, test } from 'node:test';
import {
  CHECK_INTERVAL_MS,
  RELEASES_API,
  USER_AGENT,
  checkForUpdates,
  compareVersions,
  debVersion,
  installedRelease,
  isDue,
  latestFrom,
  releaseDate,
} from '../../server/updates.ts';

const ROOT = path.resolve(import.meta.dirname, '../..');
const INSTALLED = { version: '0.22.0', released_on: '2026-12-27', source: 'package' as const };

/** The shape of github.com/nouhailler/swinux-Linux: one release per application, a .deb named after its version. */
function releases(...codetranslator: string[]) {
  return [
    { tag_name: 'weathor', draft: false, html_url: 'https://github.com/nouhailler/swinux-Linux/releases/tag/weathor', published_at: '2026-12-26T19:21:51Z', assets: [{ name: 'weathor-desktop_2.12.2_amd64.deb', updated_at: '2026-12-26T19:21:51Z' }] },
    { tag_name: 'githor', draft: false, html_url: 'https://github.com/nouhailler/swinux-Linux/releases/tag/githor', published_at: '2026-12-26T19:19:43Z', assets: [{ name: 'githor_0.16.0_amd64.deb' }] },
    ...(codetranslator.length
      ? [{ tag_name: 'codetranslator', draft: false, html_url: 'https://github.com/nouhailler/swinux-Linux/releases/tag/codetranslator', published_at: '2027-01-05T10:00:00Z', assets: codetranslator.map((name) => ({ name, updated_at: '2027-01-06T08:00:00Z' })) }]
      : []),
  ];
}

function fakeFetch(body: unknown, status = 200) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const impl = (async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init: init ?? {} });
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  }) as typeof fetch;
  return { impl, calls };
}

describe('versions of the published packages', () => {
  test('only CodeTranslator packages are read, with their version', () => {
    assert.equal(debVersion('codetranslator_0.22.0_amd64.deb'), '0.22.0');
    assert.equal(debVersion('codetranslator_1.2.3-1_all.deb'), '1.2.3');
    assert.equal(debVersion('githor_0.16.0_amd64.deb'), null);
    assert.equal(debVersion('codetranslator_0.22.0_amd64.deb.sha256'), null);
    assert.equal(debVersion('../codetranslator_0.22.0_amd64.deb'), null);
  });

  test('versions compare as numbers', () => {
    assert.ok(compareVersions('0.22.0', '0.21.9') > 0);
    assert.ok(compareVersions('0.10.0', '0.9.0') > 0);
    assert.equal(compareVersions('1.0', '1.0.0'), 0);
    assert.ok(compareVersions('0.22.0', '1.0.0') < 0);
  });

  test('the newest CodeTranslator package among all the applications', () => {
    const latest = latestFrom(releases('codetranslator_0.22.0_amd64.deb', 'codetranslator_0.23.1_amd64.deb'));
    assert.deepEqual(latest, {
      version: '0.23.1',
      asset_name: 'codetranslator_0.23.1_amd64.deb',
      published_at: '2027-01-06T08:00:00Z',
      release_url: 'https://github.com/nouhailler/swinux-Linux/releases/tag/codetranslator',
    });
    assert.equal(latestFrom(releases()), null, 'pas encore publié');
    assert.equal(latestFrom([{ draft: true, assets: [{ name: 'codetranslator_9.0.0_amd64.deb' }] }]), null, 'un brouillon ne compte pas');
    const elsewhere = latestFrom([{ html_url: 'https://evil.example/x', assets: [{ name: 'codetranslator_1.0.0_amd64.deb' }] }]);
    assert.equal(elsewhere?.release_url, 'https://github.com/nouhailler/swinux-Linux/releases', 'seul un lien github.com est repris');
    assert.throws(() => latestFrom({ message: 'Not Found' }));
  });
});

describe('the installed version and its release date', () => {
  test('from the sources: package.json and the dated heading of CHANGELOG.md', () => {
    const version = (JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf-8')) as { version: string }).version;
    const installed = installedRelease(ROOT);
    assert.equal(installed.version, version);
    assert.equal(installed.source, 'sources');
    assert.equal(installed.released_on, releaseDate(fs.readFileSync(path.join(ROOT, 'CHANGELOG.md'), 'utf-8'), version));
    assert.match(installed.released_on ?? '', /^\d{4}-\d{2}-\d{2}$/, 'la version courante a un titre daté dans CHANGELOG.md');
  });

  test('from the package (release.json), and unknown rather than invented', () => {
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'ct-release-'));
    try {
      assert.deepEqual(installedRelease(folder), { version: 'inconnue', released_on: null, source: 'sources' });
      fs.writeFileSync(path.join(folder, 'release.json'), JSON.stringify({ name: 'codetranslator', version: '0.22.0', released_on: '2026-12-27' }));
      assert.deepEqual(installedRelease(folder), INSTALLED);
    } finally {
      fs.rmSync(folder, { recursive: true, force: true });
    }
    assert.equal(releaseDate('## Non publié — Phase UI 3\n## 0.22.0 — 2026-12-27, préversion\n', '0.22.0'), '2026-12-27');
    assert.equal(releaseDate('## Non publié — 0.23.0\n', '0.23.0'), null);
    assert.equal(releaseDate('## 0.2.0 — 2026-01-01\n', '0.2'), null, 'pas de version voisine');
  });
});

describe('checking for a newer version', () => {
  const now = () => new Date('2027-01-07T09:00:00Z');

  test('a newer package is reported, with nothing but the list of releases asked', async () => {
    const fake = fakeFetch(releases('codetranslator_0.23.0_amd64.deb'));
    const result = await checkForUpdates(INSTALLED, { fetchImpl: fake.impl, now });
    assert.equal(result.status, 'update_available');
    assert.equal(result.latest?.version, '0.23.0');
    assert.equal(result.checked_at, '2027-01-07T09:00:00.000Z');
    assert.equal(fake.calls.length, 1);
    assert.equal(fake.calls[0].url, RELEASES_API);
    assert.equal(fake.calls[0].init.method ?? 'GET', 'GET');
    assert.equal(fake.calls[0].init.body, undefined, 'aucune donnée envoyée');
    const headers = fake.calls[0].init.headers as Record<string, string>;
    assert.deepEqual(Object.keys(headers).sort(), ['Accept', 'User-Agent']);
    assert.equal(headers['User-Agent'], USER_AGENT);
  });

  test('up to date, not yet published, refused or offline', async () => {
    assert.equal((await checkForUpdates(INSTALLED, { fetchImpl: fakeFetch(releases('codetranslator_0.22.0_amd64.deb')).impl, now })).status, 'up_to_date');
    assert.equal((await checkForUpdates(INSTALLED, { fetchImpl: fakeFetch(releases('codetranslator_0.21.0_amd64.deb')).impl, now })).status, 'up_to_date');
    const none = await checkForUpdates(INSTALLED, { fetchImpl: fakeFetch(releases()).impl, now });
    assert.deepEqual([none.status, none.latest], ['not_published', null]);
    const refused = await checkForUpdates(INSTALLED, { fetchImpl: fakeFetch({ message: 'rate limited' }, 403).impl, now });
    assert.equal(refused.status, 'error');
    assert.match(refused.message, /403/);
    const offline = await checkForUpdates(INSTALLED, {
      fetchImpl: (async () => {
        throw Object.assign(new TypeError('fetch failed'), { cause: { code: 'ENOTFOUND' } });
      }) as typeof fetch,
      now,
    });
    assert.equal(offline.status, 'error');
    assert.match(offline.message, /ENOTFOUND/);
    const unknown = await checkForUpdates({ ...INSTALLED, version: 'inconnue' }, { fetchImpl: fakeFetch(releases('codetranslator_9.0.0_amd64.deb')).impl, now });
    assert.notEqual(unknown.status, 'update_available', 'une version inconnue n’est pas déclarée périmée');
  });

  test('the automatic check runs at most once a day', () => {
    const t = Date.parse('2027-01-07T09:00:00Z');
    assert.equal(isDue(null, t), true);
    assert.equal(isDue('2027-01-07T08:00:00Z', t), false);
    assert.equal(isDue(new Date(t - CHECK_INTERVAL_MS).toISOString(), t), true);
    assert.equal(isDue('pas une date', t), true);
    assert.equal(isDue('2030-01-01T00:00:00Z', t), true, 'une horloge revenue en arrière ne bloque pas les vérifications');
  });
});
