import { parseMarkdown } from '@odere-pro/ui-components-kit-markdown';
import { describe, expect, it } from 'vitest';
import { find, type Entry } from './search';
import { blocksText } from './search-index';

const entry = (kind: Entry['kind'], label: string, text = '', context = 'Doc'): Entry => ({
  kind,
  label,
  context,
  href: `/${kind}/${label}`,
  text,
});
const ENTRIES = [
  entry('part', 'Architecture', 'One core does the work'),
  entry('section', 'Exit codes', 'The code 2 means a bad file', 'Command line'),
  entry('command', 'make check', 'The gate before each commit'),
  entry('command', 'make dev ci', 'Lint, then make check'),
  entry('question', 'Q-1: Does it work with my bank?', 'It can'),
  entry('question', 'Q-10: How good are the tests?', 'They have gaps'),
  entry('document', 'Architecture', 'The Übersicht of the layers'),
];
const first = (query: string, filter?: string) => find(ENTRIES, query, filter)[0]?.items[0]?.href;
const labels = (query: string, filter?: string) =>
  find(ENTRIES, query, filter).map(({ label, items }) => [label, items.map((item) => item.label)]);

describe('find', () => {
  it('shows the parts and the sections for an empty text', () => {
    expect(labels(' ')).toEqual([
      ['Parts', ['Architecture']],
      ['Sections', ['Exit codes']],
    ]);
  });

  it('puts the thing with exactly that name first', () => {
    expect(first('architecture')).toBe('/part/Architecture');
    expect(first('make check')).toBe('/command/make check');
    expect(first('Q-1')).toBe('/question/Q-1: Does it work with my bank?');
  });

  it('finds a word of the text with no case and no accent', () => {
    expect(labels('UBERSICHT')).toEqual([['Documents', ['Architecture']]]);
  });

  it('needs each word and accepts an empty index', () => {
    expect(find(ENTRIES, 'gate banana')).toEqual([]);
    expect(find([], 'gate')).toEqual([]);
  });

  it('shows one kind when a filter is on', () => {
    expect(labels('', 'command')).toEqual([['Commands', ['make check', 'make dev ci']]]);
    expect(labels('architecture', 'document')).toEqual([['Documents', ['Architecture']]]);
  });

  it('limits the results of a group', () => {
    const many = Array.from({ length: 30 }, (_, index) => entry('case', `case ${String(index)}`));
    expect(find(many, 'case', '', 5)[0]?.items).toHaveLength(5);
  });
});

describe('blocksText', () => {
  it('keeps the words of a text, code, a table and a list', () => {
    const text =
      'A `b`.\n\n### Late\n\n| C | D |\n|---|---|\n| 3 | e |\n\n- f\n\n```bash\nmake g\n```';
    const words = blocksText(parseMarkdown(text).children);
    for (const word of ['A b.', 'Late', 'C D', '3 e', 'f', 'make g']) expect(words).toContain(word);
  });
});
