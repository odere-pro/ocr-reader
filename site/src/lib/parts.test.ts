import { readFileSync, readdirSync } from 'node:fs';
import { parseMarkdown } from '@odere-pro/ui-components-kit-markdown';
import { describe, expect, it } from 'vitest';
import { readData } from './data';
import { MAX_WORDS, minutes, partOf, PARTS, proseWords, widgetOf } from './parts';

const FOLDER = 'src/content/parts';
const body = (name: string) =>
  readFileSync(`${FOLDER}/${name}.md`, 'utf8').replace(/^---\n[\s\S]*?\n---\n/, '');
const part = (text: string) => partOf('run', text, parseMarkdown(text));

describe('partOf', () => {
  it('takes the title and the lead out of the text and numbers the sections', () => {
    const found = part(
      '# Run it\n\nType one `command`.\n\n## Install\n\nText.\n\n## Test\n\nMore.',
    );
    expect(found).toMatchObject({ number: '2', title: 'Run it', lead: 'Type one command.' });
    expect(found.sections.map(({ id, number }) => [id, number])).toEqual([
      ['install', '2.1'],
      ['test', '2.2'],
    ]);
  });

  it('stops when a part has no lead or too many words', () => {
    expect(() => part('# Run it\n\n## Install')).toThrow('the part run');
    expect(() => part('')).toThrow('the part run');
    expect(() => part(`# Run it\n\n${'word '.repeat(MAX_WORDS)}`)).toThrow('words of prose');
  });
});

describe('the words of a part', () => {
  it('do not count code and tables', () => {
    expect(proseWords('One two.\n\n```bash\nmake a b c\n```\n\n| a | b |\n|---|---|\n')).toBe(2);
  });

  it('give one minute or more', () => {
    expect(minutes('')).toBe(1);
    expect(minutes('word '.repeat(600))).toBe(3);
  });
});

describe('the commands on the pages', () => {
  const texts = PARTS.map(body).join('\n');
  const found = (pattern: RegExp) => [...texts.matchAll(pattern)].map((match) => match[1] ?? '');

  it('exist in the task runner', () => {
    const known = readData('commands').map(({ name }) => name);
    const used = found(/(?<=^|`)(make [a-z-]+(?: [a-z-]+)?)/gm);
    expect(used.length).toBeGreaterThan(3);
    expect(used.filter((name) => !known.includes(name))).toEqual([]);
  });

  it('exist in the command line of the app', () => {
    const known = readData('cli').map(({ name }) => name);
    const used = found(/uv run (ocr-reader [a-z-]+)/g);
    expect(used.length).toBeGreaterThan(3);
    expect(used.filter((name) => !known.includes(name))).toEqual([]);
  });
});

describe('widgetOf', () => {
  it('finds a widget only when it is the whole paragraph', () => {
    const [alone, inline] = parseMarkdown('{{tiles}}\n\nSee {{tiles}} here.').children;
    expect(alone && widgetOf(alone)).toBe('tiles');
    expect(inline && widgetOf(inline)).toBeUndefined();
  });
});

describe('the parts of the site', () => {
  it('are the files of the folder', () => {
    expect(readdirSync(FOLDER).sort()).toEqual(PARTS.map((name) => `${name}.md`).sort());
  });

  it.each(PARTS)('%s starts with an answer and is short enough', (name) => {
    const text = body(name);
    expect(partOf(name, text, parseMarkdown(text)).sections.length).toBeGreaterThan(0);
  });
});
