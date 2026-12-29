import { describe, expect, it } from 'vitest';
import { readData } from './data';
import { failures, tiles, weakSpots } from './findings';

const RESULTS = readData('results');
const without = (name: string) => ({
  ...RESULTS,
  results: RESULTS.results.filter((row) => row.name !== name),
});

describe('tiles', () => {
  it('shows the value and the verdict of the result file', () => {
    const [amounts] = tiles(RESULTS);
    const row = RESULTS.results.find(({ name }) => name === 'amounts_exact');
    expect(amounts).toMatchObject({ value: row?.value, base: 'Goal: all' });
    expect(amounts?.verdict).toEqual({ label: row?.verdict, tone: row?.tone });
  });

  it('stops when a result is missing', () => {
    expect(() => tiles(without('amounts_exact'))).toThrow('amounts_exact');
    expect(() => weakSpots(without('review_precision'))).toThrow('review_precision');
  });
});

describe('failures', () => {
  it('shows each result that does not meet its goal', () => {
    const failed = RESULTS.results.filter(({ tone }) => tone === 'fail');
    expect(failures(RESULTS)).toHaveLength(failed.length);
  });

  it('stops on a new failure with no text', () => {
    const results = RESULTS.results.map((row) =>
      row.name === 'recipe_reuse' ? { ...row, tone: 'fail' as const } : row,
    );
    expect(() => failures({ ...RESULTS, results })).toThrow('recipe_reuse');
  });
});
