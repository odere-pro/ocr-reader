import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { failures, readResults, tiles, weakSpots } from './results';

const REAL = readFileSync('../eval/RESULTS.md', 'utf8');
const row = (metric: string, target: string, value: string, status: string) =>
  `| ${metric} | REQ-01 | ${target} | ${value} | ${status} |`;
const AMOUNTS = row('amounts_exact', '>= 1', '1.000 = 1200 of 1200 (95% CI 1.00-1.00)', 'PASS');
const SILENT = row('silent_error_free', '>= 1', '0.900 = 18 of 20 (95% CI 0.70-1.00)', 'FAIL');
const CALLS = row('zero_model_calls', '>= 1', '1.000 = 10 of 10 (95% CI 0.70-1.00)', 'PASS');
const SLOW = row('p95_latency_s', '<= 3', '149.832', 'FAIL');
const sample = (rows: string[]) =>
  [
    '- Date: 2026-01-02T03:04:05+00:00',
    '- Model: tiny:latest',
    '- Cases: 4 (1 held-out test, 3 dev), 5 runs each',
    '- Overall: FAIL',
    '## Thresholds',
    '| Metric | Req | Target | Value | Status |',
    '|---|---|---|---|---|',
    ...rows,
    '## Split: dev (3 cases)',
    row('amounts_exact', '>= 1', '0.100 = 1 of 10 (95% CI 0.00-1.00)', 'FAIL'),
  ].join('\n');

describe('readResults', () => {
  it('reads the run facts and the table of the whole run only', () => {
    const results = readResults(sample([AMOUNTS, SLOW]));
    expect(results).toMatchObject({
      date: '2026-01-02',
      model: 'tiny:latest',
      cases: 4,
      runs: 5,
      passed: false,
    });
    expect(results.metrics.get('amounts_exact')).toMatchObject({ hits: 1200, total: 1200 });
    expect(results.metrics.get('p95_latency_s')).toMatchObject({ value: 149.832, status: 'FAIL' });
  });

  it('stops when the file has no run facts or no table', () => {
    expect(() => readResults('# Eval results')).toThrow('eval/RESULTS.md');
    expect(() => readResults(sample([]))).toThrow('no thresholds');
  });
});

describe('tiles', () => {
  it('shows wrong rows that passed as a count of errors', () => {
    const values = tiles(readResults(sample([AMOUNTS, SILENT, CALLS]))).map((tile) => tile.value);
    expect(values).toEqual(['1,200 of 1,200', '2 of 20', '10 of 10']);
  });

  it('stops when a metric is missing', () => {
    expect(() => tiles(readResults(sample([SILENT, CALLS])))).toThrow('amounts_exact');
  });
});

describe('failures', () => {
  it('lists each failed threshold and no other', () => {
    const found = failures(readResults(sample([AMOUNTS, SLOW])));
    expect(found.map((item) => item.result)).toEqual(['150 s']);
  });

  it('stops when a failed threshold has no text for a reader', () => {
    const bad = row('new_metric', '>= 1', '0.500 = 1 of 2 (95% CI 0.00-1.00)', 'FAIL');
    expect(() => failures(readResults(sample([bad])))).toThrow('new_metric');
  });
});

describe('the committed results', () => {
  it('fill the tiles, the failures and the weak spots', () => {
    const results = readResults(REAL);
    const failed = [...results.metrics.values()].filter((metric) => metric.status === 'FAIL');
    expect(tiles(results)).toHaveLength(3);
    expect(failures(results)).toHaveLength(failed.length);
    expect(weakSpots(results)).toHaveLength(2);
  });
});
