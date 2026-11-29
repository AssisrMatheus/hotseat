import assert from 'node:assert/strict';
import { test } from 'node:test';
import { filtersFor, formatPatterns } from './patterns.ts';

void test("each chosen folder is sent with its source's patterns", () => {
  assert.deepEqual(
    filtersFor([
      { include: ['CLAW.USR', 'CustomSaves.lua'], path: '/games/claw' },
      { include: [], path: '/saves' }
    ]),
    { '/games/claw': ['CLAW.USR', 'CustomSaves.lua'] }
  );
});

void test('patterns read as a short list', () => {
  assert.equal(formatPatterns(['*.sav', 'Saves/']), '*.sav, Saves/');
});
