import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { ProgressData } from '../types.ts';
import Progress from './Progress.svelte';

const full: ProgressData = {
  csrf: 'c5rf',
  said: { ok: false, at: '10:00:00 UTC', text: 'That file is not <running>.' },
  jobs: [
    {
      run_id: 'live-1',
      filename: '<script>evil</script>.pdf',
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
  finished: { columns: [{ name: 'run_id', help: '' }], rows: [['done-1']] },
};
const page = (change: Partial<ProgressData> = {}) => render(Progress, { props: { data: { ...full, ...change } } }).body;

describe('Progress', () => {
  it('shows the failed action, the jobs and the finished runs', () => {
    const body = page();
    expect(body).toContain('10:00:00 UTC');
    expect(body).toContain('That file is not &lt;running>.');
    expect(body).toContain('1 of 4 pages');
    expect(body).toContain('action="/progress/cancel"');
    expect(body).toContain('value="c5rf"');
    expect(body).toContain('href="/run/done-1"');
  });

  it('says that nothing runs and nothing is finished', () => {
    const body = page({ said: null, jobs: [], finished: { columns: [], rows: [] } });
    expect(body).toContain('No file is being read.');
    expect(body).toContain('No file is finished yet.');
    expect(body).not.toContain('ui-error-note');
  });

  it('shows no error for an action that worked', () => {
    expect(page({ said: { ok: true, at: '10:00:00 UTC', text: '' } })).not.toContain('ui-error-note');
  });

  it('shows an error that has no text', () => {
    expect(page({ said: { ok: false, at: '10:00:00 UTC', text: '' } })).toContain('The action did not work.');
  });

  it('shows a file name as text', () => {
    const body = page();
    expect(body).toContain('&lt;script>evil');
    expect(body).not.toContain('<script>');
  });
});
