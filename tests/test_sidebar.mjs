// Run with Node 22+ and Edge/Chrome installed. No npm packages are required.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const browserPath = [process.env.CHROME_PATH,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/chromium', '/usr/bin/google-chrome'].find(candidate => candidate && fs.existsSync(candidate));
assert.ok(browserPath, 'Set CHROME_PATH to an installed Edge or Chrome executable.');
const temporaryRoot = fs.realpathSync(process.env.TEMP || os.tmpdir());
const profile = fs.mkdtempSync(path.join(temporaryRoot, 'graph-sidebar-test-'));
const browser = spawn(browserPath, ['--headless=new', '--disable-gpu', '--no-first-run',
  '--disable-background-networking', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'],
  { windowsHide: true, stdio: 'ignore' });
let socket;
const pause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

try {
  const portFile = path.join(profile, 'DevToolsActivePort');
  for (let attempt = 0; attempt < 150 && !fs.existsSync(portFile); attempt++) await pause(100);
  assert.ok(fs.existsSync(portFile), 'Headless browser did not expose its debugging port.');
  const port = fs.readFileSync(portFile, 'utf8').split(/\r?\n/)[0];
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const target = targets.find(item => item.type === 'page');
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  const pending = new Map();
  const errors = [];
  let counter = 0;
  socket.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
    const callback = pending.get(message.id);
    if (callback) { pending.delete(message.id); clearTimeout(callback.timer);
      message.error ? callback.reject(new Error(JSON.stringify(message.error))) : callback.resolve(message.result); }
  };
  function send(method, params = {}) {
    const id = ++counter;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { pending.delete(id); reject(new Error(`Timeout: ${method}`)); }, 15000);
      pending.set(id, { resolve, reject, timer });
      socket.send(JSON.stringify({ id, method, params }));
    });
  }
  async function evaluate(expression) {
    const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    assert.ok(!result.exceptionDetails, result.exceptionDetails?.exception?.description);
    return result.result.value;
  }
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1600, height: 1100, deviceScaleFactor: 1, mobile: false });
  await send('Page.addScriptToEvaluateOnNewDocument', {
    source: 'window.__watcherRequests = []; window.fetch = (url) => { window.__watcherRequests.push(String(url)); return Promise.reject(new Error("Offline snapshot test")); };',
  });
  const page = fileURLToPath(new URL('../index.html', import.meta.url));
  await send('Page.navigate', { url: pathToFileURL(page).href });
  let ready = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    ready = await evaluate('!!window.graphExplorer?.applyLiveGraph');
    if (ready) break;
    await pause(100);
  }
  assert.ok(ready, 'The graph viewer did not initialize.');
  await evaluate('document.fonts.ready.then(() => true)');
  assert.equal(await evaluate('window.graphExplorer.mode'), 'local');
  assert.ok(await evaluate('window.__watcherRequests.some(url => url.endsWith("/api/graph-version"))'),
    'The local viewer must retain its watcher connection.');
  const initial = await evaluate(`(() => {
    const rows = [...document.querySelectorAll('[data-group]')];
    return { labels: rows.map(row => row.closest('label').textContent),
      zero: rows.some(row => row.closest('label').querySelector('.count').textContent === '0') };
  })()`);
  assert.ok(!initial.zero, 'The initial sidebar contains empty groups.');
  assert.ok(!initial.labels.some(label => /TripoSR|^Application\d/.test(label)), 'Obsolete broad groups remain.');
  if (process.env.GRAPH_TEST_SCREENSHOT) {
    const screenshot = await send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(process.env.GRAPH_TEST_SCREENSHOT, Buffer.from(screenshot.data, 'base64'));
  }
  const result = await evaluate(`(() => {
    const group = (id, category = 'project') => ({ id, name: id, category, color: '#2563eb', defaultEnabled: true });
    const module = (id, family) => ({ id, name: id, path: id + '.py', group: family, kind: 'Module', entry: true, symbols: [] });
    const snapshot = (groups, nodes) => ({ project: 'test', root: 'test', indexedAt: '2026-11-29T00:00:00Z',
      groups, nodes, edges: [], coverage: [], importFailures: [], notes: [] });
    const check = condition => { if (!condition) throw new Error('Sidebar refresh regression'); };
    window.graphExplorer.applyLiveGraph(snapshot([
      group('project:config'), group('dependency:removed', 'dependency'), group('empty-retired', 'dependency')
    ], [module('config', 'project:config'), module('old-library', 'dependency:removed')]));
    check(!document.querySelector('[data-group="empty-retired"]'));
    const config = document.querySelector('[data-group="project:config"]');
    config.checked = false;
    config.dispatchEvent(new Event('change'));
    const scope = document.getElementById('scope');
    scope.value = 'dependency:removed';
    scope.dispatchEvent(new Event('change'));
    window.graphExplorer.applyLiveGraph(snapshot([
      group('project:config'), group('project:new_stage'), group('dependency:new_library', 'dependency')
    ], [module('config', 'project:config'), module('new', 'project:new_stage'), module('new-library', 'dependency:new_library')]));
    check(!document.querySelector('[data-group="dependency:removed"]'));
    check(![...scope.options].some(option => option.value === 'dependency:removed'));
    check(scope.value === 'all');
    check(!document.querySelector('[data-group="project:config"]').checked);
    check(document.querySelector('[data-group="project:new_stage"]').checked);
    check(document.getElementById('dependency-filters').querySelector('[data-group="dependency:new_library"]'));
    check(!document.getElementById('project-filters').querySelector('[data-group="dependency:new_library"]'));
    check(window.graphExplorer.visibleNodes.some(node => node.id === 'new' && node.lane === 'project:new_stage'));
    check(window.graphExplorer.visibleNodes.some(node => node.id === 'group:dependency:new_library' && node.lane === 'dependencies'));
    document.getElementById('reset').click();
    check(document.querySelector('[data-group="project:config"]').checked);
    check(window.graphExplorer.state.groups.has('project:new_stage'));
    check(!window.graphExplorer.state.groups.has('dependency:removed'));
    return { currentGroups: [...document.querySelectorAll('[data-group]')].length,
      visibleNodes: window.graphExplorer.visibleNodes.length };
  })()`);
  assert.equal(result.currentGroups, 3);
  assert.equal(result.visibleNodes, 3);
  assert.deepEqual(errors, [], 'Uncaught browser errors');
  console.log(`Browser regression passed: initial ${initial.labels.length} populated groups; live additions, removals, dependency lanes, filters and reset verified.`);

  const published = fileURLToPath(new URL('../public/index.html', import.meta.url));
  assert.ok(fs.existsSync(published), 'Run node build_public.mjs before the browser regression.');
  await send('Page.navigate', { url: pathToFileURL(published).href });
  let publicReady = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    publicReady = await evaluate('window.graphExplorer?.mode === "snapshot"');
    if (publicReady) break;
    await pause(100);
  }
  assert.ok(publicReady, 'The published snapshot did not initialize.');
  await evaluate('document.fonts.ready.then(() => true)');
  await pause(3300);
  const publicState = await evaluate(`(() => ({
    title: document.title, brand: document.querySelector('.title').textContent,
    logo: !!document.getElementById('spatiala-mark'),
    font: [...document.fonts].some(font => font.family === 'Allura' && font.status === 'loaded'),
    watcherScript: !!document.getElementById('live-refresh'),
    requests: window.__watcherRequests.length,
    badge: document.getElementById('snapshot').textContent,
    liveApply: typeof window.graphExplorer.applyLiveGraph,
    note: document.querySelector('.data-note')?.textContent || ''
  }))()`);
  assert.equal(publicState.title, 'Spatiala');
  assert.equal(publicState.brand, 'Spatiala');
  assert.ok(publicState.logo && publicState.font, 'Shared branding/font did not load.');
  assert.equal(publicState.watcherScript, false);
  assert.equal(publicState.requests, 0, 'The published page must not poll any endpoint.');
  assert.equal(publicState.liveApply, 'undefined');
  assert.match(publicState.badge, /^Snapshot/);
  assert.doesNotMatch(publicState.note, /follows completed watcher/);
  await evaluate(`(() => {
    const search = document.getElementById('search');
    search.value = 'pipeline/unity'; search.dispatchEvent(new Event('input'));
  })()`);
  await pause(200);
  assert.ok(await evaluate('window.graphExplorer.visibleNodes.some(node => node.path?.includes("pipeline/unity"))'),
    'Search must work in the published snapshot.');
  await evaluate('document.getElementById("reset").click()');
  if (process.env.GRAPH_PUBLIC_SCREENSHOT) {
    const screenshot = await send('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(process.env.GRAPH_PUBLIC_SCREENSHOT, Buffer.from(screenshot.data, 'base64'));
  }
  await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
  await pause(100);
  const mobile = await evaluate(`(() => ({
    headerWidth: document.querySelector('header').scrollWidth, width: innerWidth,
    mark: getComputedStyle(document.querySelector('.brand')).display !== 'none',
    wordmark: getComputedStyle(document.querySelector('.title')).fontFamily
  }))()`);
  assert.ok(mobile.headerWidth <= mobile.width, 'Spatiala header must fit a mobile viewport.');
  assert.ok(mobile.mark && mobile.wordmark.includes('Allura'));
  assert.deepEqual(errors, [], 'Uncaught browser errors after snapshot navigation');
  console.log('Published browser regression passed: no watcher requests, snapshot badge, search, Spatiala font/mark and mobile header verified.');
} finally {
  if (socket) socket.close();
  browser.kill();
  await pause(500);
  // Delete only this test's checked, generated profile directory.
  const resolved = fs.realpathSync(profile);
  if (path.dirname(resolved) === temporaryRoot && path.basename(resolved).startsWith('graph-sidebar-test-')) {
    try { fs.rmSync(resolved, { recursive: true, force: true }); } catch { /* Browser shutdown can retain a temporary lock. */ }
  }
}
