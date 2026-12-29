import { describe, expect, it } from 'vitest';
import { randomBytes } from 'node:crypto';
import {
  indexProblems,
  MAX_SCRIPT_BYTES,
  pageProblems,
  scriptProblems,
  siteProblems,
} from './dist';

const PAGES: Record<string, string> = { 'docs/cli/': '<h2 id="exit-codes">Exit codes</h2>' };
const problems = (html: string) => pageProblems('index.html', html, (path) => PAGES[path] ?? null);

describe('pageProblems', () => {
  it('accepts links to pages, anchors and other sites', () => {
    const html =
      '<p id="top"></p><a href="#top">a</a><a href="/ocr-reader/docs/cli/#exit-codes">b</a><a href="https://example.com/x">c</a>';
    expect(problems(html)).toEqual([]);
  });

  it.each([
    ['a missing page', '<a href="/ocr-reader/docs/gone/">a</a>', 'missing page'],
    ['a missing anchor', '<a href="/ocr-reader/docs/cli/#gone">a</a>', 'missing anchor'],
    ['a link with no base', '<img src="/diagrams/x.svg">', 'links outside /ocr-reader/'],
    ['a repeated id', '<p id="a"></p><p id="a"></p>', 'repeats the id a'],
    ['an inline style', '<p style="color:red">a</p>', 'inline style'],
    ['an inline script', '<script>go()</script>', 'inline script'],
  ])('finds %s', (_, html, message) => {
    expect(problems(html).join()).toContain(message);
  });

  it('does not read code samples as tags', () => {
    expect(problems('<code>&lt;a href="/gone/"&gt;</code>')).toEqual([]);
  });
});

describe('indexProblems', () => {
  const read = (path: string) => PAGES[path] ?? null;
  const index = (...addresses: string[]) => JSON.stringify(addresses.map((href) => ({ href })));

  it('accepts an index of pages and anchors of the site', () => {
    expect(
      indexProblems(index('/ocr-reader/docs/cli/', '/ocr-reader/docs/cli/#exit-codes'), read),
    ).toEqual([]);
  });

  it('finds a missing index, an empty index, a missing page and a missing anchor', () => {
    expect(indexProblems(null, read)).toEqual(['search.json is missing']);
    expect(indexProblems('[]', read)).toEqual(['search.json has no entry']);
    expect(indexProblems(index('/ocr-reader/docs/gone/'), read).join()).toContain('missing page');
    expect(indexProblems(index('/ocr-reader/docs/cli/#gone'), read).join()).toContain(
      'missing anchor',
    );
  });
});

describe('scriptProblems', () => {
  const html = '<script type="module" src="/ocr-reader/_astro/a.js"></script>';
  const half = randomBytes(MAX_SCRIPT_BYTES)
    .toString('base64')
    .slice(0, MAX_SCRIPT_BYTES * 0.8);
  const read = (path: string) =>
    ({
      '_astro/a.js': `import "./b.js";0,"${half}"`,
      '_astro/b.js': `import "./a.js";0,"${half}"`,
    })[path] ?? null;

  it('adds the scripts that a script imports and counts each one time', () => {
    expect(scriptProblems('index.html', html, read).join()).toContain('more than 30000');
    expect(
      scriptProblems('index.html', html, (path) => (path.endsWith('a.js') ? 'a' : null)),
    ).toEqual([]);
  });
});

describe('siteProblems', () => {
  it('fails on a folder with no page', () => {
    expect(siteProblems('src/lib')).toEqual(['src/lib has no page']);
  });
});
