import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  isShortcut,
  normalizeAppId,
  runGameId,
  storeAppId
} from './steamApps.ts';

const SHORTCUT = '3123456789';

void test('every form Steam uses for a shortcut normalises to the unsigned app id', () => {
  assert.equal(normalizeAppId(SHORTCUT), SHORTCUT);
  assert.equal(normalizeAppId(storeAppId(SHORTCUT)), SHORTCUT);
  assert.equal(normalizeAppId(-1171510507), SHORTCUT);
  assert.equal(normalizeAppId(runGameId(SHORTCUT)), SHORTCUT);
});

void test("Steam's stores get a shortcut's unsigned id, never the signed one", () => {
  assert.equal(storeAppId(SHORTCUT), 3123456789);
});

void test('a Steam game id passes through unchanged', () => {
  assert.equal(normalizeAppId('620'), '620');
  assert.equal(isShortcut('620'), false);
  assert.equal(runGameId('620'), '620');
});

void test('a shortcut launches by its 64-bit game id', () => {
  assert.equal(isShortcut(SHORTCUT), true);
  assert.equal(
    runGameId(SHORTCUT),
    ((BigInt(SHORTCUT) << 32n) | 0x02000000n).toString()
  );
});
