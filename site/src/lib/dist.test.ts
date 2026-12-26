import { describe, expect, it } from 'vitest';
import { pageProblems, siteProblems } from './dist';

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

describe('siteProblems', () => {
  it('fails on a folder with no page', () => {
    expect(siteProblems('src/lib')).toEqual(['src/lib has no page']);
  });
});
