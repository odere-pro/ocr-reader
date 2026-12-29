import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { readData, SCHEMAS } from './data';

const NAMES = Object.keys(SCHEMAS) as (keyof typeof SCHEMAS)[];
const folderWith = (content?: unknown): string => {
  const root = mkdtempSync(join(tmpdir(), 'site-data-'));
  mkdirSync(join(root, 'data'));
  if (content !== undefined) writeFileSync(join(root, 'data/limits.json'), JSON.stringify(content));
  return root;
};

describe('readData', () => {
  it.each(NAMES)('reads %s of the repo', (name) => {
    expect(readData(name)).toBeTruthy();
  });

  it('names the file when it is missing', () => {
    expect(() => readData('limits', folderWith())).toThrow('site/data/limits.json');
  });

  it.each([
    ['an unknown key', [{ name: 'a', value: '1', extra: 1 }]],
    ['a wrong type', [{ name: 'a', value: 1 }]],
    ['an empty list', []],
  ])('stops on %s and names the file', (_, content) => {
    expect(() => readData('limits', folderWith(content))).toThrow('site/data/limits.json is wrong');
  });
});
