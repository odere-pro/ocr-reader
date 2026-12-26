import { createHash } from 'node:crypto';
import { cpSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const out = process.env.UI_OUT ?? `${here}../src/adapters/dashboard/static`;
const modules = `${here}node_modules`;
const LICENCES = {
  'LICENSE-ui-components-kit.txt': '@odere-pro/ui-components-kit-svelte/LICENSE',
  'LICENSE-svelte.txt': 'svelte/LICENSE.md',
  'LICENSE-geist.txt': '@odere-pro/ui-components-kit-css/fonts/geist/OFL.txt',
  'LICENSE-fragment-mono.txt': '@odere-pro/ui-components-kit-css/fonts/fragment-mono/OFL.txt',
};
const CONFIG = [
  'index.html',
  'manifest.mjs',
  'package-lock.json',
  'package.json',
  'tsconfig.json',
  'vite.config.ts',
];

const byBytes = (a, b) => Buffer.compare(Buffer.from(a), Buffer.from(b));
const hash = (path) => createHash('sha256').update(readFileSync(path)).digest('hex');

for (const [name, source] of Object.entries(LICENCES)) cpSync(`${modules}/${source}`, `${out}/${name}`);

const sources = createHash('sha256');
const code = readdirSync(`${here}src`, { recursive: true, withFileTypes: true })
  .filter((entry) => entry.isFile() && !entry.name.endsWith('.test.ts') && !entry.name.startsWith('.'))
  .map((entry) => `${entry.parentPath}/${entry.name}`.slice(here.length).replaceAll('\\', '/'));
for (const path of [...CONFIG, ...code].sort(byBytes))
  sources.update(`${path}\0`).update(readFileSync(here + path)).update('\0');

const names = readdirSync(out).filter((name) => name !== 'manifest.json' && !name.startsWith('.'));
const files = Object.fromEntries(names.sort(byBytes).map((name) => [name, hash(`${out}/${name}`)]));
writeFileSync(`${out}/manifest.json`, `${JSON.stringify({ sources: sources.digest('hex'), files }, null, 2)}\n`);
