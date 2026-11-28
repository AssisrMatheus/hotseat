import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isOk, LaunchSchema, parseReply } from './schemas.ts';

void test('a success reply parses and narrows as ok', () => {
  const reply = parseReply(LaunchSchema, {
    managed: true,
    ok: true,
    swapped: false
  });
  assert.ok(isOk(reply));
});

void test('an error reply keeps its name and message and is not ok', () => {
  const reply = parseReply(LaunchSchema, {
    error: 'GameRunningError',
    message: 'running'
  });
  assert.ok(!isOk(reply));
  assert.equal(reply.error, 'GameRunningError');
});

void test('a malformed reply becomes an InvalidResponse error instead of reaching the UI', () => {
  const reply = parseReply(LaunchSchema, { ok: true, swapped: 'yes' });
  assert.ok(!isOk(reply));
  assert.equal(reply.error, 'InvalidResponse');
});
