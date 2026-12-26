import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { RunsData } from '../types.ts';
import Runs from './Runs.svelte';

const bad = '<script>alert(1)</script>';
const data: RunsData = {
  filters: [{ name: 'text', label: 'Text', value: 'kept words', help: 'Any text.', kind: 'text', choices: [], any: false }],
  ignored: [],
  slow: false,
  pager: [{ label: 'Previous', href: null }, { label: 'Next', href: '/runs?text=kept+words&page=2' }],
  note: 'A note.',
  table: { columns: [{ name: 'run_id', help: '' }, { name: 'filename', help: '' }], rows: [['r1', 'a.pdf']] },
};
const show = (given: Partial<RunsData> = {}) => render(Runs, { props: { data: { ...data, ...given } } }).body;
const pagers = (body: string) => body.match(/<nav/g)?.length ?? 0;

describe('Runs', () => {
  it('shows the rows between two pagers and keeps the filter', () => {
    const body = show();
    expect(body).toMatch(/<form[^>]*action="\/runs"/);
    expect(body).toContain('value="kept words"');
    expect(body).toContain('href="/run/r1"');
    expect(pagers(body)).toBe(2);
    expect(body).toMatch(/<a[^>]*href="\/runs\?text=kept\+words&amp;page=2"/);
    expect(body).toContain('<span>Previous</span>');
  });

  it('shows one pager and a text when there is no row', () => {
    const body = show({ table: { columns: [], rows: [] } });
    expect(body).toContain('No runs.');
    expect(pagers(body)).toBe(1);
  });

  it('says that a search was too slow in place of the rows', () => {
    const body = show({ slow: true, table: { columns: [], rows: [] } });
    expect(body).toContain('This search took too long. Choose a shorter time or fewer words.');
    expect(body).toContain('value="kept words"');
    expect(body).not.toContain('No runs.');
  });

  it('tells each filter that it ignored', () => {
    const body = show({ ignored: ['since: not a day or time', 'page: not a number'] });
    expect(body).toContain('Ignored: since: not a day or time');
    expect(body).toContain('Ignored: page: not a number');
  });

  it('escapes the text of the data', () => {
    const [filter] = data.filters;
    const body = show({ ignored: [bad], note: bad, filters: [{ ...filter!, value: bad, label: bad, help: bad }], table: { ...data.table, rows: [[bad, bad]] } });
    expect(body).toContain('&lt;script>');
    expect(body).not.toContain('<script>');
  });
});
