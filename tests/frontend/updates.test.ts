/** Settings, "Version": what is said from GET /api/v1/updates (src/lib/updates.ts). */
import assert from 'node:assert/strict';
import { describe, test } from 'node:test';
import type { UpdateCheckResult, UpdateState } from '../../src/types/api.ts';
import { frenchDay, frenchMoment, installCommands, summarize } from '../../src/lib/updates.ts';

const check = (over: Partial<UpdateCheckResult>): UpdateCheckResult => ({
  checked_at: '2027-01-07T09:05:00Z',
  status: 'up_to_date',
  installed_version: '0.22.0',
  latest: { version: '0.22.0', asset_name: 'codetranslator_0.22.0_amd64.deb', published_at: '2026-12-27T20:00:00Z', release_url: 'https://github.com/nouhailler/swinux-Linux/releases/tag/codetranslator' },
  message: 'Vous avez la dernière version publiée (0.22.0).',
  automatic: false,
  ...over,
});
const state = (last: UpdateCheckResult | null): UpdateState => ({
  installed: { version: '0.22.0', released_on: '2026-12-27', source: 'package' },
  automatic: false,
  interval_hours: 24,
  releases_page: 'https://github.com/nouhailler/swinux-Linux/releases',
  last_check: last,
});

describe('version section of the settings', () => {
  test('dates in French, never shifted by the time zone', () => {
    assert.equal(frenchDay('2026-12-27'), '27 décembre 2026');
    assert.equal(frenchDay('2027-01-01T00:30:00Z'), '1 janvier 2027');
    assert.equal(frenchDay(null), null);
    assert.equal(frenchDay('hier'), null);
    assert.equal(frenchMoment('2027-01-07T09:05:00Z', 'Europe/Paris'), '7 janvier 2027 à 10:05');
    assert.equal(frenchMoment('pas une date'), null);
  });

  test('each result says what it is, the message of the server kept', () => {
    assert.equal(summarize(null).title, 'Jamais vérifié');
    assert.deepEqual(summarize(check({})).tone, 'success');
    const newer = summarize(check({ status: 'update_available', latest: { version: '0.23.0', asset_name: 'codetranslator_0.23.0_amd64.deb', published_at: null, release_url: 'https://github.com/x' }, message: 'La version 0.23.0 est disponible.' }));
    assert.deepEqual([newer.tone, newer.title, newer.detail], ['pending', 'Nouvelle version disponible : 0.23.0', 'La version 0.23.0 est disponible.']);
    assert.equal(summarize(check({ status: 'not_published', latest: null })).title, 'Pas encore publié');
    assert.equal(summarize(check({ status: 'error', latest: null, message: 'Vérification impossible (réseau indisponible : ENOTFOUND).' })).tone, 'unavailable');
  });

  test('install commands only for a newer, well-named package; nothing is installed for the user', () => {
    assert.deepEqual(installCommands(state(check({}))), []);
    assert.deepEqual(installCommands(state(null)), []);
    const newer = check({ status: 'update_available', latest: { version: '0.23.0', asset_name: 'codetranslator_0.23.0_amd64.deb', published_at: null, release_url: 'https://github.com/x' } });
    assert.deepEqual(installCommands(state(newer)), ['codetranslator stop', 'sudo apt install ./codetranslator_0.23.0_amd64.deb']);
    const odd = check({ status: 'update_available', latest: { version: '0.23.0', asset_name: 'codetranslator_0.23.0_amd64.deb; rm -rf ~', published_at: null, release_url: 'https://github.com/x' } });
    assert.deepEqual(installCommands(state(odd)), []);
  });
});
