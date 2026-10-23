import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';

const source = readFileSync(new URL('../music_domain/assets/artist_search.js', import.meta.url), 'utf8');
const {matchingArtists} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const artists = [
  {name: 'Erykah Badu', aliases: ['에리카 바두', '에리카바두'], key: 'badu'},
  {name: 'Maxwell', aliases: ['맥스웰'], key: 'maxwell'},
  {name: 'D’Angelo', aliases: ['디앤젤로'], key: 'dangelo'},
  {name: 'Adele', aliases: ['아델'], key: 'adele'},
];

test('a single letter immediately matches all relevant artists, prefix first', () => {
  const results = matchingArtists(artists, 'a');
  assert.equal(results[0].key, 'adele');
  assert.equal(results.length, 4);
});

test('case, Korean aliases and partial names identify the same artist once', () => {
  for (const query of ['E', 'ER', 'erykah', 'badu', '바', '바두', '에리카 바두', '에리카바두']) {
    assert.equal(matchingArtists(artists, query)[0].key, 'badu');
    assert.equal(matchingArtists(artists, query).filter(a => a.key === 'badu').length, 1);
  }
  assert.equal(matchingArtists(artists, '맥')[0].key, 'maxwell');
  assert.equal(matchingArtists(artists, "d'angelo")[0].key, 'dangelo');
});

test('initial or cleared input exposes the whole artist directory', () => {
  for (const query of ['', '  ']) {
    assert.equal(matchingArtists(artists, query).length, artists.length);
    assert.deepEqual(new Set(matchingArtists(artists, query).map(a => a.key)), new Set(artists.map(a => a.key)));
  }
});

test('unknown or punctuation-only input has no suggestions', () => {
  for (const query of ['!!!', 'no-such-artist']) assert.deepEqual(matchingArtists(artists, query), []);
});

test('broad input never discards matching artists beyond a fixed result limit', () => {
  const many = Array.from({length: 30}, (_, i) => ({name: `Artist ${i}`, aliases: [], key: String(i)}));
  assert.equal(matchingArtists(many, 'a').length, 30);
});
