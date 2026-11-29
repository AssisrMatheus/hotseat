import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { localeFor } from './i18n.ts';
import { m } from './paraglide/messages.js';

const keys = (locale: string) =>
  Object.keys(
    JSON.parse(readFileSync(`messages/${locale}.json`, 'utf8')) as object
  ).sort();

void test('Brazilian and European Portuguese Steam clients get pt-BR; others English', () => {
  assert.equal(localeFor('brazilian'), 'pt-BR');
  assert.equal(localeFor('Portuguese'), 'pt-BR');
  assert.equal(localeFor('english'), 'en');
  assert.equal(localeFor('toString'), 'en');
});

void test('every English message has a Portuguese translation', () => {
  assert.deepEqual(keys('pt-BR'), keys('en'));
});

void test('counts use real plural forms in both languages', () => {
  assert.match(
    m.foundCandidates({ count: 1, game: 'X' }, { locale: 'en' }),
    /1 possible save folder for/
  );
  assert.match(
    m.foundCandidates({ count: 3, game: 'X' }, { locale: 'en' }),
    /3 possible save folders/
  );
  assert.match(
    m.foundCandidates({ count: 1, game: 'X' }, { locale: 'pt-BR' }),
    /1 possível pasta/
  );
  assert.match(
    m.foundCandidates({ count: 2, game: 'X' }, { locale: 'pt-BR' }),
    /2 possíveis pastas/
  );
});
