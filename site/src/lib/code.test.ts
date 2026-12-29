import { describe, expect, it } from 'vitest';
import { colour, PLACEHOLDER } from './code';

const kinds = (code: string, language: string) =>
  colour(code, language).flatMap(({ text, kind }) => (kind === undefined ? [] : [[text, kind]]));

describe('colour', () => {
  it('marks the parts of a shell command', () => {
    expect(kinds("make check --all 'a b' # now\nls -l", 'bash')).toEqual([
      ['make', 'name'],
      ['--all', 'option'],
      ["'a b'", 'string'],
      ['# now', 'comment'],
      ['ls', 'name'],
      ['-l', 'option'],
    ]);
  });

  it('tells a key of JSON from its value', () => {
    expect(kinds('{"a": "b", "c": 1}', 'json')).toEqual([
      ['"a"', 'name'],
      ['"b"', 'string'],
      ['"c"', 'name'],
      ['1', 'option'],
    ]);
  });

  it.each(['bash', 'python', 'json', 'toml', 'text', ''])('keeps each letter of %s', (language) => {
    const code = 'a = "b" # c\n[d]\nprint(x=1) --e <f>\n';
    expect(
      colour(code, language)
        .map(({ text }) => text)
        .join(''),
    ).toBe(code);
  });

  it('gives no piece for empty code', () => {
    expect(colour('', 'bash')).toEqual([]);
  });
});

describe('PLACEHOLDER', () => {
  it.each(['make x <file>', 'parse …', 'run ...'])('finds the part to replace in %s', (code) => {
    expect(PLACEHOLDER.test(code)).toBe(true);
  });

  it.each(['make check', 'a < b', 'ls samples/a.csv'])('accepts %s', (code) => {
    expect(PLACEHOLDER.test(code)).toBe(false);
  });
});
