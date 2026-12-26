import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { MetricsData } from '../types.ts';
import Metrics from './Metrics.svelte';

const full: MetricsData = {
  groups: [
    {
      name: 'North star',
      help: 'The one number that matters most.',
      tiles: [{ name: 'Straight-through rate', value: '92%', detail: 'Files that need no person.' }],
    },
    {
      name: 'Counter metrics',
      help: '',
      tiles: Array.from({ length: 11 }, (_, i) => ({ name: `Counter ${i}`, value: String(i), detail: '' })),
    },
  ],
  tables: [
    {
      title: 'Models (per page)',
      help: 'How long the model needs.',
      table: { columns: [{ name: 'model', help: 'The name.' }], rows: [['<script>evil</script>.gguf']] },
    },
    { title: 'Errors', help: 'Why files failed.', table: { columns: [], rows: [] } },
  ],
};
const page = (data: MetricsData) => render(Metrics, { props: { data } }).body;

describe('Metrics', () => {
  it('shows each group and each table with its help', () => {
    const body = page(full);
    expect(body).toContain('North star');
    expect(body).toContain('The one number that matters most.');
    expect(body).toContain('92%');
    expect(body).toContain('Files that need no person.');
    expect(body).toContain('Counter 10');
    expect(body).toContain('id="table-models-per-page-"');
    expect(body).toContain('How long the model needs.');
  });

  it('says that a table has no row', () => {
    const body = page(full);
    expect(body).toContain('Why files failed.');
    expect(body).toContain('No data yet.');
  });

  it('shows a text of a cell as text', () => {
    const body = page(full);
    expect(body).toContain('&lt;script>evil');
    expect(body).not.toContain('<script>');
  });

  it('links the JSON, also with no data', () => {
    for (const data of [full, { groups: [], tables: [] }]) {
      const body = page(data);
      expect(body).toContain('href="/metrics.json"');
      expect(body).toContain('The numbers as JSON, for scripts');
    }
  });
});
