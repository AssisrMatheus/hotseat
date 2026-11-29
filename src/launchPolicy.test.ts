import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createPasses, decideLaunch, PASS_TTL_MS } from './launchPolicy.ts';
import type { Game, Overview } from './schemas.ts';

const game = (overrides: Partial<Game> = {}): Game => ({
  candidates: [],
  managed: false,
  name: 'Game',
  on_disk: null,
  roots: [],
  setup: 'new',
  ...overrides
});

const overview = (
  profiles: number,
  games: Record<string, Game>,
  firstLaunchSetup = true
): Overview => ({
  active_profile: 'a',
  agents: [],
  games,
  ludusavi: false,
  ok: true,
  profiles: Array.from({ length: profiles }, (_, index) => ({
    avatar: '',
    color: '#000',
    id: String.fromCharCode(97 + index),
    name: `P${String(index)}`
  })),
  settings: { agent: 'auto', first_launch_setup: firstLaunchSetup },
  vault_dir: '/vault'
});

const managed = game({
  managed: true,
  on_disk: 'a',
  roots: ['/x'],
  setup: 'done'
});

void test('a managed game asks who is playing when there are several profiles', () => {
  assert.deepEqual(
    decideLaunch(overview(2, { '10': managed }), '10', 'LaunchApp'),
    {
      gameName: 'Game',
      kind: 'ask'
    }
  );
});

void test('a managed game with one profile is still backed up before launch, without asking', () => {
  assert.deepEqual(
    decideLaunch(overview(1, { '10': managed }), '10', 'LaunchApp'),
    {
      gameName: 'Game',
      kind: 'prepare',
      profileId: 'a'
    }
  );
});

void test('the first launch of a game Hotseat has never seen runs setup', () => {
  assert.deepEqual(decideLaunch(overview(2, {}), '10', 'LaunchApp'), {
    gameName: null,
    kind: 'setup'
  });
  assert.deepEqual(
    decideLaunch(overview(2, { '10': game() }), '10', 'LaunchApp'),
    {
      gameName: 'Game',
      kind: 'setup'
    }
  );
});

void test('setup is asked once: a skipped or finished game launches untouched', () => {
  for (const setup of ['skipped', 'done'] as const) {
    assert.deepEqual(
      decideLaunch(overview(2, { '10': game({ setup }) }), '10', 'LaunchApp'),
      {
        kind: 'pass'
      }
    );
  }
});

void test('turning first-launch setup off lets unknown games launch untouched', () => {
  assert.deepEqual(decideLaunch(overview(2, {}, false), '10', 'LaunchApp'), {
    kind: 'pass'
  });
});

void test('other game actions (install, update) are never intercepted', () => {
  assert.deepEqual(
    decideLaunch(overview(2, { '10': managed }), '10', 'InstallApp'),
    {
      kind: 'pass'
    }
  );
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
