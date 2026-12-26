import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { LogsData } from '../types.ts';
import Logs from './Logs.svelte';

const bad = '<script>alert(1)</script>';
const data: LogsData = {
  filters: [{ name: 'text', label: 'Text', value: 'kept words', help: 'Any text.', kind: 'text', choices: [], any: false }],
  ignored: [],
  slow: false,
  pager: [{ label: 'Older', href: '/logs?text=kept+words&before=1' }],
  note: 'A note.',
  events: [{ id: 1, ts: '2026-01-02T03:04:05', level: 'info', event: 'job.done', run_id: 'r1', job_id: null, summary: '', fields: '{}' }],
};
const show = (given: Partial<LogsData> = {}) => render(Logs, { props: { data: { ...data, ...given } } }).body;
const pagers = (body: string) => body.match(/<nav/g)?.length ?? 0;

describe('Logs', () => {
  it('shows the rows between two pagers and keeps the filter', () => {
    const body = show();
    expect(body).toMatch(/<form[^>]*action="\/logs"/);
    expect(body).toContain('value="kept words"');
    expect(body).toContain('href="/run/r1"');
    expect(pagers(body)).toBe(2);
  });

  it('shows one pager and a text when there is no row', () => {
    const body = show({ events: [] });
    expect(body).toContain('No events.');
    expect(pagers(body)).toBe(1);
  });

  it('says that a search was too slow in place of the rows', () => {
    const body = show({ slow: true, events: [] });
    expect(body).toContain('This search took too long. Choose a shorter time or fewer words.');
    expect(body).toContain('value="kept words"');
    expect(body).not.toContain('No events.');
  });

  it('tells each filter that it ignored', () => {
    const body = show({ ignored: ['since: not a day or time', 'page: not a number'] });
    expect(body).toContain('Ignored: since: not a day or time');
    expect(body).toContain('Ignored: page: not a number');
  });

  it('escapes the text of the data', () => {
    const [filter] = data.filters;
    const body = show({ ignored: [bad], note: bad, filters: [{ ...filter!, value: bad, label: bad, help: bad }], events: data.events.map((event) => ({ ...event, event: bad, summary: bad, fields: bad })) });
    expect(body).toContain('&lt;script>');
    expect(body).not.toContain('<script>');
  });
});
