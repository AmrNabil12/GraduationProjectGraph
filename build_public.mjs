/** Produce Vercel's static index.html from the shared local viewer. */
import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const watcherScript = /<script\b[^>]*\bid=["']live-refresh["'][^>]*>[\s\S]*?<\/script\s*>/gi;
const viewerScript = /(<script\b[^>]*\bid=["']graph-viewer["'][^>]*>)([\s\S]*?)(<\/script\s*>)/gi;

export function publicPage(source) {
  const watchers = [...source.matchAll(watcherScript)];
  if (watchers.length !== 1) throw new Error('Expected exactly one local watcher script (id=live-refresh).');
  let result = source.replace(watcherScript, '');
  if (!result.includes('data-graph-mode="local"')) throw new Error('The source viewer must declare local graph mode.');
  result = result.replace('data-graph-mode="local"', 'data-graph-mode="snapshot"');
  let viewers = 0;
  result = result.replace(viewerScript, (_, opening, code, closing) => {
    viewers++;
    const modes = [...code.matchAll(/\bconst LOCAL_VIEW\s*=[\s\S]*?;/g)];
    if (modes.length !== 1) throw new Error('Expected one viewer mode declaration.');
    const staticCode = code.replace(/\bconst LOCAL_VIEW\s*=[\s\S]*?;/, 'const LOCAL_VIEW = false;');
    if (/\bfetch\s*\(|\/api\/graph/.test(staticCode)) throw new Error('Network polling must not be present in the published viewer.');
    return opening + staticCode + closing;
  });
  if (viewers !== 1) throw new Error('Expected exactly one main viewer script (id=graph-viewer).');
  return result;
}

export function buildPublic(root) {
  const output = path.join(root, 'public');
  const page = publicPage(readFileSync(path.join(root, 'index.html'), 'utf8'));
  mkdirSync(output, { recursive: true });
  const temporary = path.join(output, 'index.html.tmp');
  writeFileSync(temporary, page, 'utf8');
  renameSync(temporary, path.join(output, 'index.html'));
  console.log('Built public/index.html: Spatiala snapshot, with the local watcher script removed.');
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  buildPublic(path.dirname(fileURLToPath(import.meta.url)));
}
