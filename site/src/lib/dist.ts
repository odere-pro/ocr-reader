import { existsSync, globSync, readFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { gzipSync } from 'node:zlib';

const BASE = '/ocr-reader/';
const TAG = /<[a-z][^>]*>/gi;
const ADDRESS = /\s(?:href|src)="([^"]*)"/g;
const ID = /\sid="([^"]+)"/g;
const SCRIPT = /<script[^>]*\ssrc="([^"]+)"/g;
const IMPORT = /(?:from|import)\s*["'](\.[^"']+)["']/g;
export const MAX_SCRIPT_BYTES = 30_000;
const INLINE = [
  { name: 'an inline style', found: /<[^>]+\sstyle=|<style\b/i },
  { name: 'an inline script', found: /<script(?![^>]*\ssrc=)[^>]*>/i },
  { name: 'an inline event', found: /<[^>]+\son[a-z]+=/i },
];

const all = (text: string, pattern: RegExp): string[] =>
  [...text.matchAll(pattern)].map((match) => match[1] ?? '');
const tagsOf = (html: string): string => (html.match(TAG) ?? []).join('\n');
const idsOf = (html: string): string[] => all(tagsOf(html), ID);

export function pageProblems(
  page: string,
  html: string,
  read: (path: string) => string | null,
): string[] {
  const ids = idsOf(html);
  const twice = ids
    .filter((id, index) => ids.indexOf(id) !== index)
    .map((id) => `repeats the id ${id}`);
  const inline = INLINE.filter(({ found }) => found.test(tagsOf(html))).map(
    ({ name }) => `has ${name}`,
  );
  const links = all(tagsOf(html), ADDRESS).flatMap((address) => {
    if (/^(?:https?:|mailto:)/.test(address)) return [];
    const [path = '', anchor] = address.split('#');
    if (path !== '' && !path.startsWith(BASE)) return [`links outside ${BASE}: ${address}`];
    const target = path === '' ? html : read(path.slice(BASE.length));
    if (target === null) return [`links to a missing page: ${address}`];
    return anchor && !idsOf(target).includes(decodeURIComponent(anchor))
      ? [`links to a missing anchor: ${address}`]
      : [];
  });
  return [...new Set([...twice, ...inline, ...links])].map((problem) => `${page} ${problem}`);
}

export function indexProblems(
  index: string | null,
  read: (path: string) => string | null,
): string[] {
  if (index === null) return ['search.json is missing'];
  const entries = JSON.parse(index) as { href: string }[];
  if (entries.length === 0) return ['search.json has no entry'];
  const links = entries.map(({ href }) => `<a href="${href}">`).join('');
  return pageProblems('search.json', links, read);
}

export function scriptProblems(
  page: string,
  html: string,
  read: (path: string) => string | null,
): string[] {
  const seen = new Set<string>();
  const add = (path: string): number => {
    const text = seen.has(path) ? null : read(path);
    seen.add(path);
    if (text === null) return 0;
    const inner = all(text, IMPORT).map((name) => `_astro/${basename(name)}`);
    return gzipSync(text).length + inner.reduce((sum, name) => sum + add(name), 0);
  };
  const size = all(html, SCRIPT).reduce((sum, path) => sum + add(path.slice(BASE.length)), 0);
  return size > MAX_SCRIPT_BYTES
    ? [`${page} loads ${size} bytes of compressed script, more than ${MAX_SCRIPT_BYTES}`]
    : [];
}

export function siteProblems(folder: string): string[] {
  const read = (path: string): string | null => {
    const file = join(folder, path === '' || path.endsWith('/') ? `${path}index.html` : path);
    return existsSync(file) ? readFileSync(file, 'utf8') : null;
  };
  const pages = globSync('**/*.html', { cwd: folder });
  if (pages.length === 0) return [`${folder} has no page`];
  return [
    ...pages.flatMap((page) => {
      const html = readFileSync(join(folder, page), 'utf8');
      return [...pageProblems(page, html, read), ...scriptProblems(page, html, read)];
    }),
    ...indexProblems(read('search.json'), read),
  ];
}
