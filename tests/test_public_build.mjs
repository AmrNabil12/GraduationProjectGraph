import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { publicPage } from '../build_public.mjs';

const source = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const data = page => page.match(/<script id="graph-data"[^>]*>([\s\S]*?)<\/script>/)[1];

test('published page contains the same graph and viewer, without the live connection script', () => {
  const published = publicPage(source);
  assert.equal(data(published), data(source));
  assert.match(published, /data-graph-mode="snapshot"/);
  assert.match(published, /const LOCAL_VIEW = false;/);
  assert.doesNotMatch(published, /id="live-refresh"|refreshLiveGraph|\/api\/graph/);
  assert.match(published, /id="search"/);
  assert.match(published, /id="project-filters"/);
  assert.match(published, /id="export"/);
  assert.match(source, /id="live-refresh"/);
  assert.match(source, /data-graph-mode="local"/);
});

test('both versions have the same Spatiala brand, embedded font and image-to-3D mark', () => {
  for (const page of [source, publicPage(source)]) {
    assert.match(page, /<title>Spatiala<\/title>/);
    assert.match(page, /class="title">Spatiala<\/h1>/);
    assert.match(page, /id="spatiala-mark"/);
    assert.match(page, /data:font\/ttf;base64,/);
    assert.match(page, /SIL OPEN FONT LICENSE Version 1.1/);
  }
});

test('public conversion is deterministic and leaves the local source unchanged', () => {
  assert.equal(publicPage(source), publicPage(source));
  assert.equal(readFileSync(new URL('../index.html', import.meta.url), 'utf8'), source);
});

test('build refuses an unexpected template rather than publishing a live connection accidentally', () => {
  assert.throws(() => publicPage(source.replace('id="live-refresh"', 'id="changed"')), /watcher script/);
  assert.throws(() => publicPage(source.replace('id="graph-viewer"', 'id="changed"')), /main viewer script/);
});
