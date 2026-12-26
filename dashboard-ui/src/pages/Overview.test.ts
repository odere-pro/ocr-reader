import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { OverviewData } from '../types.ts';
import Overview from './Overview.svelte';

const table = (rows: OverviewData['recent']['rows']) => ({
  columns: ['run_id', 'filename', 'status'].map((name) => ({ name, help: '' })),
  rows,
});
const day = (date: number, jobs: number, rate: number | null) => ({
  day: `2026-12-${String(date).padStart(2, '0')}`,
  jobs,
  straight_through_rate: rate,
});
const full: OverviewData = {
  csrf: 'c5rf',
  tiles: ['Rate', 'Verified', 'Jobs', 'Failed', 'Time', 'Model calls'].map((name, i) => ({
    name,
    value: `${i + 90}%`,
    detail: `About ${name}`,
  })),
  jobs: [
    {
      run_id: 'live-1',
      filename: '<script>alert(1)</script>.pdf',
      stage: 'ocr',
      now: 'page 2',
      pages_done: 1,
      pages_total: 4,
      fraction: 0.25,
      elapsed: '12 s',
      quiet: '1 s',
      state: 'running',
    },
  ],
  days: [day(1, 3, 0.857), day(2, 5, null), day(3, 7, 1)],
  services: { columns: [{ name: 'service', help: '' }], rows: [['worker-api']] },
  recent: table([['done-1', '<script>evil</script>.csv', 'ok']]),
};
const empty: OverviewData = {
  csrf: 'c5rf',
  tiles: [],
  jobs: [],
  days: [],
  services: { columns: [], rows: [] },
  recent: table([]),
};
const page = (change: Partial<OverviewData> = {}) => render(Overview, { props: { data: { ...full, ...change } } }).body;
const text = (html: string) => html.replace(/<!--.*?-->/gs, '').replace(/\s+/g, ' ');
const NEEDS_TWO = 'after 2 days with a rate';

describe('Overview', () => {
  it('shows the tiles, the jobs, the services and the recent runs', () => {
    const body = page();
    for (const { name, value, detail } of full.tiles) {
      expect(body).toContain(name);
      expect(body).toContain(value);
      expect(body).toContain(detail);
    }
    expect(body).toContain('href="/run/live-1"');
    expect(body).toContain('href="/run/done-1"');
    expect(body).toContain('worker-api');
  });

  it('draws the jobs of each day, marks the latest day and skips a day with no rate', () => {
    const body = text(page());
    expect(body.match(/data-marked=""/g)).toHaveLength(1);
    expect(body).toMatch(/<span data-part="number"> ?7 ?<\/span>/);
    expect(body).toContain('<th scope="row">12-02</th><td>5</td>');
    expect(body).toContain('<th scope="row">12-01</th><td>85.7 %</td>');
    expect(body).toContain('<th scope="row">12-03, latest</th><td>100 %</td>');
    expect(body.match(/<th scope="row">12-02/g)).toHaveLength(1);
    expect(body).not.toContain(NEEDS_TWO);
  });

  it('shows only the latest 7 days and says so', () => {
    const body = page({ days: Array.from({ length: 20 }, (_, i) => day(i + 1, i, 0.5)) });
    expect(body).toContain('Only the last 7 days');
    expect(body).not.toContain('12-13');
    expect(body).toContain('12-14');
    expect(body).toContain('12-20');
  });

  it('draws bars but no line for one day', () => {
    const body = page({ days: [day(1, 3, 0.5)] });
    expect(body).toContain('ui-bar-chart');
    expect(body).not.toContain('ui-line-chart');
    expect(body).toContain(NEEDS_TWO);
  });

  it('draws bars but no line when no day has a rate', () => {
    const body = page({ days: [day(1, 3, null), day(2, 0, null)] });
    expect(body).toContain('ui-bar-chart');
    expect(body).not.toContain('ui-line-chart');
    expect(body).toContain(NEEDS_TWO);
  });

  it('says that there are no runs and draws no chart', () => {
    const body = page(empty);
    expect(body).toContain('No runs yet.');
    expect(body).toContain('No file is being read.');
    expect(body).not.toContain('ui-bar-chart');
    expect(body).not.toContain('ui-line-chart');
  });

  it('shows a file name as text', () => {
    const body = page();
    expect(body).toContain('&lt;script>alert(1)');
    expect(body).toContain('&lt;script>evil');
    expect(body).not.toContain('<script>');
  });
});
