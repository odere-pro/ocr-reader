import { readFileSync, readdirSync } from 'node:fs';
import { parseMarkdown } from '@odere-pro/ui-components-kit-markdown';
import { describe, expect, it } from 'vitest';
import { minutes, PARTS, splitPart, widgetOf } from './parts';

const FOLDER = 'src/content/parts';
const MAX_WORDS = 450;
const source = (body: string) => ({
  name: 'x',
  label: 'X',
  number: '1',
  body,
  tree: parseMarkdown(body),
});
const body = (name: string) =>
  readFileSync(`${FOLDER}/${name}.md`, 'utf8').replace(/^---\n[\s\S]*?\n---\n/, '');
const prose = (text: string) => text.replace(/```[\s\S]*?```/g, '').split(/\s+/).filter(Boolean);

describe('splitPart', () => {
  it('takes the title and the lead out of the text', () => {
    const { part, children } = splitPart(source('# The idea\n\nOne `file` in.\n\n## Why\n\nText.'));
    expect(part).toMatchObject({ id: 'part-x', title: 'The idea', lead: 'One file in.' });
    expect(part.sections).toEqual([{ id: 'why', label: 'Why' }]);
    expect(children.map((node) => node.type)).toEqual(['heading', 'paragraph']);
  });

  it('stops when a part has no lead', () => {
    expect(() => splitPart(source('# The idea\n\n## Why'))).toThrow('the part x');
    expect(() => splitPart(source(''))).toThrow('the part x');
  });
});

describe('widgetOf', () => {
  it('finds a widget only when it is the whole paragraph', () => {
    const [alone, inline] = parseMarkdown('{{tiles}}\n\nSee {{tiles}} here.').children;
    expect(alone && widgetOf(alone)).toBe('tiles');
    expect(inline && widgetOf(inline)).toBeUndefined();
  });
});

describe('minutes', () => {
  it('is never less than one', () => {
    expect(minutes('')).toBe(1);
    expect(minutes('word '.repeat(600))).toBe(3);
  });
});

describe('the parts of the home page', () => {
  it('are the files of the folder', () => {
    expect(readdirSync(FOLDER).sort()).toEqual(PARTS.map(({ name }) => `${name}.md`).sort());
  });

  it.each(PARTS)('$name is short enough to read', ({ name }) => {
    expect(prose(body(name)).length).toBeLessThanOrEqual(MAX_WORDS);
  });

  it('use each heading one time, so each link has one target', () => {
    const ids = PARTS.flatMap(({ name }) => parseMarkdown(body(name)).headings.map(({ id }) => id));
    expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
  });
});
