import assert from 'node:assert/strict';
import { test } from 'node:test';
import { filtersFor, formatPatterns, parsePatterns } from './patterns.ts';

void test('typed patterns split on commas and lines, without blanks', () => {
  assert.deepEqual(parsePatterns(' *.USR, Saves/ ,,\n!cache/ '), [
    '*.USR',
    'Saves/',
    '!cache/'
  ]);
});

void test('patterns survive a round trip through the text field', () => {
  const patterns = ['*.sav', '!Assets/'];
  assert.deepEqual(parsePatterns(formatPatterns(patterns)), patterns);
});

void test('a folder with no patterns is sent without filters, so it is managed whole', () => {
  assert.deepEqual(filtersFor(['/a', '/b'], { '/a': '*.sav', '/b': '  ' }), {
    '/a': ['*.sav']
  });
});
