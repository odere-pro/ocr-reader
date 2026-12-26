import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { FilterField } from '../types.ts';
import Filters from './Filters.svelte';

const text: FilterField = { name: 'text', label: 'Text', value: '', help: '', kind: 'text', choices: [], any: false };
const show = (...filters: Partial<FilterField>[]) =>
  render(Filters, { props: { action: '/logs', filters: filters.map((given) => ({ ...text, ...given })) } }).body;

describe('Filters', () => {
  it('sends a GET form to its own path, also with Enter, and can clear it', () => {
    const body = show({});
    expect(body).toMatch(/<form[^>]*method="get"[^>]*action="\/logs"/);
    expect(body).toMatch(/<input[^>]*type="submit"[^>]*hidden/);
    expect(body).toMatch(/<a[^>]*href="\/logs"[^>]*>[^]*?Clear/);
  });

  it('keeps the value of each kind of field', () => {
    const body = show(
      { value: 'a"b' },
      { name: 'since', kind: 'time', value: '2026-01-02T00:00' },
      { name: 'level', kind: 'choice', value: 'error', choices: ['info', 'error'], any: true },
      { name: 'event', kind: 'suggest', value: 'job.*', choices: ['job.done'] },
    );
    expect(body).toContain('value="a&quot;b"');
    expect(body).toMatch(/type="datetime-local"[^>]*name="since"[^>]*value="2026-01-02T00:00"[^>]*step="1"/);
    expect(body).toMatch(/<option value="error" selected/);
    expect(body).toMatch(/<option value=""[^>]*>All/);
    expect(body).toMatch(/name="event"[^>]*value="job\.\*"/);
    expect(body).toContain('<option value="job.done"');
  });

  it('keeps a choice that the list does not hold', () => {
    const body = show({ name: 'bank', kind: 'choice', value: 'gone', choices: ['here'], any: true });
    expect(body).toMatch(/<option value="gone" selected/);
  });

  it('has no All option when one choice is always set', () => {
    const body = show({ name: 'size', kind: 'choice', value: '50', choices: ['50', '100'] });
    expect(body).not.toContain('>All');
    expect(body).toMatch(/<option value="50" selected/);
  });

  it.each(['2026-01-02', 'yesterday', '2026-13-45T00:00'])('shows the odd time %s as text', (value) => {
    const body = show({ name: 'since', kind: 'time', value });
    expect(body).toContain(`value="${value}"`);
    expect(body).not.toContain('datetime-local');
  });

  it('accepts lists that are empty, hold a blank or hold a text twice', () => {
    const body = show(
      { name: 'bank', kind: 'choice', any: true },
      { name: 'size', kind: 'choice' },
      { name: 'type', kind: 'choice', choices: ['', 'pdf', 'pdf'], any: true },
      { name: 'event', kind: 'suggest', choices: ['', 'a', 'a'] },
    );
    expect(body.match(/<option value="pdf"/g)).toHaveLength(1);
    expect(body.match(/<option value="a"/g)).toHaveLength(1);
  });

  it('explains the filters that have a help text', () => {
    expect(show({ help: 'Upper and lower case are the same.' })).toContain('Upper and lower case are the same.');
    expect(show({})).not.toContain('How the filters work');
  });
});
