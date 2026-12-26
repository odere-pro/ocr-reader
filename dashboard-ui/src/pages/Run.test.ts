import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { Job, LogEvent, RunData } from '../types.ts';
import Run from './Run.svelte';

const none = { columns: [], rows: [] };
const event: LogEvent = {
  id: 7,
  ts: '2026-12-26T10:00:00+00:00',
  level: 'info',
  event: 'job.started',
  run_id: 'r1',
  job_id: 'j1',
  summary: 'The job started',
  fields: '{}',
};
const job: Job = {
  run_id: 'r1',
  filename: 'scan.pdf',
  stage: 'read',
  now: 'page 1',
  pages_done: 1,
  pages_total: 4,
  fraction: 0.25,
  elapsed: '12 s',
  quiet: '2 s',
  state: 'running',
};
const base: RunData = {
  csrf: 'token-1',
  run_id: 'r1',
  finished: false,
  jobs: [],
  facts: none,
  pages: none,
  calls: none,
  events: [event],
  logs: '/logs?run=r1',
  metadata: '',
};
const table = (name: string, cell: string) => ({ columns: [{ name, help: '' }], rows: [[cell]] });
const finished: Partial<RunData> = {
  finished: true,
  facts: table('filename', 'may.pdf'),
  pages: table('method', 'ocr-page'),
  calls: table('model', 'model-a'),
  metadata: '{\n  "bank": "acme"\n}',
};
const show = (given: Partial<RunData>) => render(Run, { props: { data: { ...base, ...given } } }).body;
const titles = (body: string) => [...body.matchAll(/<h2[^>]*>(.*?)<\/h2>/gs)].map(([, text = '']) => text.replace(/<!--.*?-->/g, '').trim());

describe('Run', () => {
  it('shows each part of a finished run', () => {
    const body = show(finished);
    expect(titles(body)).toEqual(['Result', 'Pages', 'Model calls', 'Log events', 'Metadata']);
    for (const text of ['may.pdf', 'ocr-page', 'model-a', 'job.started', '"bank": "acme"', 'href="/logs?run=r1"'])
      expect(body).toContain(text);
    expect(body).toMatch(/<code[^>]*>r1<\/code>/);
    expect(body).not.toContain('Not finished');
  });

  it('says what a finished run does not have', () => {
    const body = show({ finished: true, events: [], logs: '' });
    for (const text of ['No pages were recorded.', 'No model was called.', 'No metadata was stored.'])
      expect(body).toContain(text);
  });

  it('lets the user cancel a running run', () => {
    const body = show({ jobs: [job] });
    expect(body).toContain('Not finished: it is in progress, or it stopped.');
    expect(body).toMatch(/<form[^>]*method="post"[^>]*action="\/progress\/cancel"/);
    expect(body).toContain('value="token-1"');
    expect(body).toContain('Cancel');
    expect(titles(body)).toEqual(['Log events']);
  });

  it('shows a run that has only events', () => {
    const body = show({});
    expect(body).toContain('Not finished');
    expect(body).toContain('job.started');
    expect(body).not.toContain('<form');
    expect(body).not.toContain('No file is being read.');
  });

  it('escapes the text of the data', () => {
    const bad = '<script>x</script>';
    const body = show({ ...finished, run_id: bad, facts: table('filename', bad), metadata: bad });
    expect(body).not.toContain('<script>');
    expect(body.match(/&lt;script>/g)?.length).toBeGreaterThanOrEqual(3);
    expect(show({ jobs: [{ ...job, filename: bad }] })).not.toContain('<script>');
  });
});
