import { parseMarkdown } from '@odere-pro/ui-components-kit-markdown';
import { describe, expect, it } from 'vitest';
import { find, type Entry } from './search';
import { entriesOf } from './search-index';

const TEXT = [
  '# Command line',
  '',
  'Run the app from a shell.',
  '',
  '## Exit codes',
  '',
  'The code `2` means a bad file.',
  '',
  '### Timeouts',
  '',
  '| Code | Meaning |',
  '|---|---|',
  '| 3 | The model was late |',
  '',
  '## Dashboard',
  '',
  '- Open the Übersicht page.',
].join('\n');
const DOC = {
  title: 'Command line',
  description: 'Each command and option.',
  group: 'Use it',
  href: '/base/docs/cli/',
  tree: parseMarkdown(TEXT),
};
const ENTRIES = entriesOf(DOC);
const labels = (entries: readonly Entry[], query: string) =>
  find(entries, query).map(({ label, items }) => [label, items.map((item) => item.label)]);

describe('entriesOf', () => {
  it('makes one entry for the page and one for each section', () => {
    expect(ENTRIES.map(({ label, context, href, page }) => [label, context, href, page])).toEqual([
      ['Command line', 'Use it', '/base/docs/cli/', true],
      ['Exit codes', 'Command line', '/base/docs/cli/#exit-codes', false],
      ['Dashboard', 'Command line', '/base/docs/cli/#dashboard', false],
    ]);
  });

  it('keeps the text of a paragraph, inline code, a small heading, a table and a list', () => {
    expect(ENTRIES[0]?.text).toContain('Each command and option.');
    expect(ENTRIES[0]?.text).toContain('Run the app from a shell.');
    expect(ENTRIES[1]?.text).toContain('The code 2 means a bad file.');
    expect(ENTRIES[1]?.text).toContain('Timeouts');
    expect(ENTRIES[1]?.text).toContain('The model was late');
    expect(ENTRIES[2]?.text).toContain('Open the Übersicht page.');
  });
});

describe('find', () => {
  it('shows each page for an empty text', () => {
    expect(labels(ENTRIES, '  ')).toEqual([['Pages', ['Command line']]]);
  });

  it('finds a section by a word of its text, with no case and no accent', () => {
    expect(labels(ENTRIES, 'UBERSICHT')).toEqual([['Sections', ['Dashboard']]]);
    expect(labels(ENTRIES, 'late model')).toEqual([['Sections', ['Exit codes']]]);
  });

  it('needs each word of the text', () => {
    expect(find(ENTRIES, 'late dashboard')).toEqual([]);
    expect(find([], 'late')).toEqual([]);
  });

  it('puts a match in the name before a match in the text', () => {
    const entries = [
      { label: 'Limits', context: 'A', href: '/a/#l', text: 'the codes of the app', page: false },
      { label: 'Exit codes', context: 'A', href: '/a/#e', text: 'numbers', page: false },
    ];
    expect(labels(entries, 'codes')).toEqual([['Sections', ['Exit codes', 'Limits']]]);
  });

  it('shows at most the limit of sections and gives the address and the context', () => {
    const many = Array.from({ length: 30 }, (_, index) => ({
      label: `Part ${String(index)}`,
      context: 'Doc',
      href: `/d/#p${String(index)}`,
      text: 'same word',
      page: false,
    }));
    const [group] = find(many, 'word', 5);
    expect(group?.items).toHaveLength(5);
    expect(group?.items[0]).toEqual({ label: 'Part 0', context: 'Doc', href: '/d/#p0' });
  });
});
