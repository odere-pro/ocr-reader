import { describe, expect, it } from 'vitest';
import { docPath, linksOf } from './links';

const FILES = new Set([
  'docs/cli.md',
  'docs/STYLE.md',
  'docs/adr/README.md',
  'README.md',
  'docs/diagrams/data-flow.svg',
  'site/src/content/parts/run.md',
]);
const kindOf = (path: string) => (FILES.has(path) ? 'file' : path === 'samples' ? 'dir' : null);

describe('docPath', () => {
  it('gives each doc a lower-case address with a slash at the end', () => {
    expect(docPath('docs/STYLE.md')).toBe('docs/style/');
    expect(docPath('docs/adr/0001-model.md')).toBe('docs/adr/0001-model/');
  });

  it('puts a README at the address of its folder', () => {
    expect(docPath('docs/adr/README.md')).toBe('docs/adr/');
  });
});

describe('linksOf', () => {
  it('sends a link to a doc to its page and keeps the anchor', () => {
    expect(linksOf('docs/models.md', kindOf)('cli.md#exit-codes')).toBe(
      '/ocr-reader/docs/cli/#exit-codes',
    );
    expect(linksOf('docs/cli.md', kindOf)('adr/README.md')).toBe('/ocr-reader/docs/adr/');
  });

  it('sends a link to another repo file to GitHub', () => {
    const link = linksOf('docs/cli.md', kindOf);
    expect(link('../README.md')).toBe(
      'https://github.com/odere-pro/ocr-reader/blob/main/README.md',
    );
    expect(link('../samples/')).toBe('https://github.com/odere-pro/ocr-reader/tree/main/samples');
  });

  it('sends a link to a part to the page of the part', () => {
    expect(linksOf('site/src/content/parts/idea.md', kindOf)('run.md#install')).toBe(
      '/ocr-reader/#install',
    );
    expect(linksOf('site/src/content/parts/idea.md', kindOf)('run.md')).toBe(
      '/ocr-reader/#part-run',
    );
  });

  it('serves a diagram from the site', () => {
    expect(linksOf('docs/cli.md', kindOf)('diagrams/data-flow.svg')).toBe(
      '/ocr-reader/diagrams/data-flow.svg',
    );
  });

  it('stops on a link to a missing file or a file outside the repo', () => {
    const link = linksOf('docs/cli.md', kindOf);
    expect(() => link('gone.md')).toThrow('docs/cli.md links to a missing file: gone.md');
    expect(() => link('../../README.md')).toThrow('missing file');
  });
});
