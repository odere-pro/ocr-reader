import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { LogEvent } from '../types.ts';
import Events from './Events.svelte';

const event: LogEvent = {
  id: 1,
  ts: '2026-01-02T03:04:05',
  level: 'error',
  event: 'job.failed',
  run_id: 'r/1',
  job_id: 'job-7',
  summary: 'code=timeout',
  fields: '{\n  "code": "timeout"\n}',
};
const show = (...events: LogEvent[]) => render(Events, { props: { events } }).body;

describe('Events', () => {
  it('shows each fact of an event and its fields in a box for the keyboard', () => {
    const body = show(event);
    for (const text of ['2026-01-02T03:04:05', 'job.failed', 'job-7', 'code=timeout', '"code": "timeout"'])
      expect(body).toContain(text);
    expect(body).toContain('href="/run/r%2F1"');
    expect(body).toContain('data-tone="fail"');
    expect(body).toMatch(/<pre[^>]*tabindex="0"/);
  });

  it('says that there is no event', () => {
    expect(show()).toContain('No events.');
    expect(show()).not.toContain('<table');
  });

  it('shows an event with empty values', () => {
    const body = show({ ...event, level: '', event: ' ', run_id: null, job_id: null, summary: '', fields: '' });
    expect(body).toContain('No name');
    expect(body).not.toContain('href=');
    expect(body).not.toContain('<pre');
  });

  it('escapes the text of a document', () => {
    const bad = '<script>alert(1)</script>';
    const body = show({ ...event, level: bad, event: bad, run_id: bad, job_id: bad, summary: bad, fields: bad });
    expect(body).toContain('&lt;script>');
    expect(body).not.toContain('<script>');
  });
});
