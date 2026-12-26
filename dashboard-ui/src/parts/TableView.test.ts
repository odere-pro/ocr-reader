import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import TableView from './TableView.svelte';

const table = {
  columns: [
    { name: 'run_id', help: 'The id.' },
    { name: 'status', help: '' },
    { name: 'total_s', help: '' },
  ],
  rows: [
    ['r/1', 'needs_review', 1234.567],
    ['<script>', 'ok', null],
  ],
};

describe('TableView', () => {
  it('links a run, marks numbers and escapes the text', () => {
    const { body } = render(TableView, { props: { table, caption: 'Runs' } });
    expect(body).toContain('href="/run/r%2F1"');
    expect(body).toContain('1,234.57');
    expect(body).toContain('data-num');
    expect(body).toContain('&lt;script>');
    expect(body).not.toContain('<script>');
    expect(body).toContain('data-tone="warn"');
  });

  it('puts a long text behind a button', () => {
    const long = { columns: [{ name: 'a', help: '' }, { name: 'b', help: '' }], rows: [['short text', 'x'.repeat(81)]] };
    const { body } = render(TableView, { props: { table: long, caption: 'Texts' } });
    expect(body.match(/<button/g)).toHaveLength(1);
    expect(body).toContain(`${'x'.repeat(40)}…`);
    expect(body).toContain('x'.repeat(81));
  });

  it('says that there is no row', () => {
    const { body } = render(TableView, { props: { table: { columns: [], rows: [] }, caption: 'Runs', empty: 'No runs yet.' } });
    expect(body).toContain('No runs yet.');
  });
});
