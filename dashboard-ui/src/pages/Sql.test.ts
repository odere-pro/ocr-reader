import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { SqlData } from '../types.ts';
import Sql from './Sql.svelte';

const base: SqlData = {
  query: 'SELECT * FROM v_kpi',
  tables: ['runs', 'pages'],
  views: ['v_kpi'],
  examples: [{ label: 'Slowest runs', href: '/sql?q=slow' }],
  insights: [{ group: 'Quality', questions: [{ label: 'Which banks fail?', href: '/sql?q=banks' }] }],
  error: null,
  note: '',
  table: null,
};
const show = (given: Partial<SqlData>) => render(Sql, { props: { data: { ...base, ...given } } }).body;
const column = (name: string, help = '') => ({ name, help });

describe('Sql', () => {
  it('holds the query in a GET form and lists the questions and names', () => {
    const body = show({});
    expect(body).toMatch(/<form[^>]*method="get"[^>]*action="\/sql"/);
    expect(body).toMatch(/<textarea[^>]*name="q"[^>]*>SELECT \* FROM v_kpi<\/textarea>/);
    expect(body).toContain('Run the query');
    expect(body).toContain('read-only');
    for (const text of ['Quality', 'Which banks fail?', 'Slowest runs', 'href="/sql?q=banks"', 'v_kpi', 'runs'])
      expect(body).toContain(text);
    expect(body).not.toContain('<table');
  });

  it('shows the error in place of a result', () => {
    const body = show({ error: 'no such table: nope' });
    expect(body).toContain('no such table: nope');
    expect(body).toContain('run it again');
    expect(body).not.toContain('<table');
    expect(show({ error: '' })).toContain('The query failed.');
  });

  it('says that the query gave no rows', () => {
    const body = show({ note: '0 rows', table: { columns: [column('a')], rows: [] } });
    expect(body).toContain('0 rows');
    expect(body).toContain('The query gave no rows.');
  });

  it('shows columns with the same name or no name', () => {
    const columns = [column('n', 'A number.'), column('n', 'A number.'), column('')];
    const body = show({ note: '1 row', table: { columns, rows: [['first', 'second', 'third']] } });
    expect(body.match(/<th scope="col">(<!---->)?(Column|Meaning)/g)).toHaveLength(2);
    expect(body.match(/<th /g)).toHaveLength(6);
    for (const text of ['first', 'second', 'third']) expect(body).toContain(text);
    expect(body.match(/A number\./g)).toHaveLength(1);
  });

  it('escapes the text of the query, the error and the cells', () => {
    const bad = '</textarea><script>x</script>';
    const table = { columns: [column(bad)], rows: [[bad]] };
    for (const body of [show({ query: bad, table }), show({ error: bad })]) {
      expect(body).not.toContain('<script>');
      expect(body).toContain('&lt;script>');
    }
  });
});
