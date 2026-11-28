import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createPasses, decideLaunch, PASS_TTL_MS } from './launchPolicy.ts';
import type { Overview } from './schemas.ts';

const overview = (profiles: number, managed: boolean): Overview => ({
  active_profile: 'a',
  agents: [],
  games: {
    '10': {
      candidates: [],
      managed,
      name: 'Game',
      on_disk: 'a',
      roots: managed ? ['/x'] : []
    }
  },
  ludusavi: false,
  ok: true,
  profiles: Array.from({ length: profiles }, (_, index) => ({
    color: '#000',
    id: String.fromCharCode(97 + index),
    name: `P${String(index)}`
  })),
  settings: { agent: 'auto' }
});

void test('a game Hotseat does not manage launches untouched', () => {
  assert.deepEqual(decideLaunch(overview(2, false), '10', 'LaunchApp'), {
    kind: 'pass'
  });
  assert.deepEqual(decideLaunch(overview(2, true), '99', 'LaunchApp'), {
    kind: 'pass'
  });
});

void test('a managed game asks who is playing when there are several profiles', () => {
  assert.deepEqual(decideLaunch(overview(2, true), '10', 'LaunchApp'), {
    gameName: 'Game',
    kind: 'ask'
  });
});

void test('a managed game with one profile is still backed up before launch, without asking', () => {
  assert.deepEqual(decideLaunch(overview(1, true), '10', 'LaunchApp'), {
    gameName: 'Game',
    kind: 'prepare',
    profileId: 'a'
  });
});

void test('other game actions (install, update) are never intercepted', () => {
  assert.deepEqual(decideLaunch(overview(2, true), '10', 'InstallApp'), {
    kind: 'pass'
  });
});

void test('before the first overview loads, launches pass instead of blocking', () => {
  assert.deepEqual(decideLaunch(null, '10', 'LaunchApp'), { kind: 'pass' });
});

void test('a relaunch pass works once and expires', () => {
  let now = 0;
  const passes = createPasses(() => now);
  passes.grant('10');
  assert.equal(passes.take('10'), true);
  assert.equal(passes.take('10'), false);
  passes.grant('10');
  now = PASS_TTL_MS + 1;
  assert.equal(passes.take('10'), false);
});
