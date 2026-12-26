import { readdirSync, readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import BlockView from './BlockView.svelte';
import { PAGES, pageOf } from './pages.ts';
import type { Block } from './types.ts';

const bad = '<script>alert(1)</script>';
const none = { columns: [], rows: [] };
const table = (name: string, ...cells: (string | number | null)[]) => ({
  columns: [{ name, help: `About ${name}.` }],
  rows: cells.map((cell) => [cell]),
});
const csrf = 'c5rf';
const job = {
  ...{ run_id: 'r/1', filename: bad, stage: 'read', now: 'page 2', pages_done: 1, pages_total: 4 },
  ...{ fraction: 0.25, elapsed: '12 s', quiet: '1 s', state: 'running' },
};
const event = {
  ...{ id: 7, ts: '2026-01-02T03:04:05', level: 'error', event: 'job.failed', run_id: 'r/1' },
  ...{ job_id: 'job-7', summary: bad, fields: '{"code": "timeout"}' },
};
const field = { name: 'text', label: 'Text', value: 'kept "words"', help: 'Any text.', kind: 'text', choices: [], any: false };
const listing = {
  ...{ filters: [field], ignored: [], slow: false, note: 'Page 1 of 2' },
  pager: [{ label: 'Previous', href: null }, { label: 'Next', href: '/runs?page=2' }],
};
const day = (date: number, straight_through_rate: number | null) => ({
  day: `2026-12-${String(date).padStart(2, '0')}`,
  jobs: date,
  straight_through_rate,
});
const DATA: Record<string, any> = {
  '/': { csrf, tiles: [{ name: 'Rate', value: '92%', detail: 'Good.' }], jobs: [job], days: [day(1, 0.857), day(2, null), day(3, 1)], services: table('service', 'worker'), recent: table('run_id', 'r/1') },
  '/progress': { csrf, said: { ok: false, at: '10:00', text: '' }, jobs: [job], finished: none },
  '/runs': { ...listing, table: table('filename', bad) },
  '/logs': { ...listing, events: [event] },
  '/metrics': { groups: [{ name: 'Input', help: 'What goes in.', tiles: [{ name: 'Rows', value: '3', detail: '' }] }], tables: [{ title: 'Errors', help: 'Why files failed.', table: none }] },
  '/sql': { query: bad, tables: ['runs'], views: ['v_kpi'], examples: [{ label: 'Slowest', href: '/sql?q=slow' }], insights: [{ group: 'Quality', questions: [{ label: 'Which banks fail?', href: '/sql?q=banks' }] }], error: null, note: '1 row(s)', table: table('n', bad) },
  '/config': { csrf, available: true, source: 'defaults', change: 'Change them.', can_check: true, said: { ok: true, at: '10:00', text: bad }, groups: [{ name: 'Model', help: 'Which model.', table: table('setting', 'num_ctx') }] },
  '/inspector': { csrf, state: 'off', text: 'It is off.', url: null, action: 'on', said: null },
  '/run/r1': { csrf, run_id: 'r1', finished: true, jobs: [], facts: table('filename', bad), pages: none, calls: table('model', 'model-a'), events: [event], logs: '/logs?run=r1', metadata: '{"bank": "acme"}' },
};
const draw = (block: Block) => render(BlockView, { props: { block } }).body;
const show = (path: string, change: object = {}) =>
  pageOf(path)!
    .blocks({ ...DATA[path], ...change })
    .map((block) => (block ? draw(block) : ''))
    .join('')
    .replace(/<!--.*?-->/gs, '')
    .replace(/\s+/g, ' ');
const count = (body: string, part: string) => body.split(part).length - 1;

describe('each page', () => {
  it.each([
    ['/', ['92%', 'Good.', 'worker', 'href="/run/r%2F1"', '1 of 4 pages', 'action="/progress/cancel"', 'value="c5rf"', 'value="r/1"']],
    ['/progress', ['No details were given.', '10:00', 'No file is finished yet.', 'data-tone="pass"']],
    ['/runs', ['method="get" action="/runs"', 'value="kept &quot;words&quot;"', 'href="/runs?page=2"', '<span>Previous</span>', 'Any text.']],
    ['/logs', ['job.failed', 'Job: job-7', 'timeout', 'data-tone="fail"', 'href="/run/r%2F1"', 'tabindex="0"']],
    ['/metrics', ['href="/metrics.json"', 'What goes in.', 'Why files failed.', 'No data yet.']],
    ['/sql', ['name="q"', 'action="/sql"', 'Which banks fail?', 'Slowest', 'v_kpi', '1 row(s)', 'About n.']],
    ['/config', ['num_ctx', 'action="/config/check"', 'Done at 10:00', 'Which model.']],
    ['/inspector', ['<p role="status">It is off.', 'action="/inspector/on"']],
    ['/run/r1', ['model-a', 'No pages were recorded.', 'href="/logs?run=r1"', 'acme', '<code>r1</code>']],
  ])('%s shows its data, and a text of the data stays text', (path, texts) => {
    const body = show(path);
    for (const text of texts) expect(body).toContain(text);
    expect(body).not.toContain('<script>');
    if (JSON.stringify(DATA[path]).includes(bad)) expect(body).toContain('&lt;script>');
  });
});

describe('the states of a page', () => {
  it('has a text for each empty table', () => {
    const body = show('/', { jobs: [], days: [], services: none, recent: none });
    for (const text of ['No file is being read.', 'No runs yet.', 'No server has reported yet.']) expect(body).toContain(text);
    expect(body).not.toContain('-chart');
  });

  it('shows a pager on both sides of the rows, and one with no rows', () => {
    expect(count(show('/runs'), '<nav')).toBe(2);
    expect(count(show('/runs', { table: none }), '<nav')).toBe(1);
  });

  it('tells a slow search and each ignored filter', () => {
    const body = show('/runs', { slow: true, pager: [], table: none, ignored: ['page: not a number'] });
    for (const text of ['took too long', 'Ignored: page: not a number', 'kept &quot;words&quot;']) expect(body).toContain(text);
    expect(body).not.toContain('No runs.');
  });

  it('shows the error of a query in place of a result', () => {
    expect(show('/sql', { error: 'no such table', table: null })).toContain('no such table');
    expect(show('/sql', { error: '', table: null })).toContain('The query failed.');
  });

  it('shows columns with the same name or no name', () => {
    const columns = ['n', 'n', ''].map((name) => ({ name, help: '' }));
    const body = show('/sql', { table: { columns, rows: [['first', 'second', 'third']] } });
    for (const text of ['first', 'second', 'third']) expect(body).toContain(text);
  });

  it('shows a run in progress with its Cancel, and a stopped run without one', () => {
    const live = { finished: false, jobs: [job], facts: none };
    expect(show('/run/r1', live)).toContain('action="/progress/cancel"');
    const stopped = show('/run/r1', { ...live, jobs: [] });
    expect(stopped).toContain('Not finished');
    for (const text of ['/progress/cancel', 'No file is being read.', 'Metadata']) expect(stopped).not.toContain(text);
    expect(show('/', { jobs: [{ ...job, state: 'cancelling' }] })).not.toContain('/progress/cancel');
  });

  it('has no check without a model and no settings without a config', () => {
    expect(show('/config', { can_check: false })).not.toContain('/config/check');
    expect(show('/config', { available: false })).toContain('started without a config');
  });

  it('opens the inspector safely in a new tab when it is on', () => {
    const body = show('/inspector', { url: 'http://127.0.0.1:6274/', action: 'off' });
    for (const text of ['href="http://127.0.0.1:6274/"', 'noreferrer noopener', 'action="/inspector/off"'])
      expect(body).toContain(text);
  });
});

describe('cells, charts and filters', () => {
  it('formats numbers, marks them and puts a long text behind a button', () => {
    const body = draw({ title: 'T', table: table('n', 1234.567, 0.123456, null) });
    for (const text of ['1,234.57', '0.1235', '–', 'data-num']) expect(body).toContain(text);
    expect(draw({ title: 'T', table: table('n', 'x'.repeat(81)) })).toContain(`${'x'.repeat(40)}…`);
  });

  it('draws the last 7 days, and a line only after 2 days with a rate', () => {
    expect(show('/')).toContain('ui-line-chart');
    expect(show('/', { days: [day(1, 0.5), day(2, null)] })).toContain('after 2 days with a rate');
    const body = show('/', { days: Array.from({ length: 20 }, (_, i) => day(i + 1, 0.5)) });
    expect(body).toContain('Only the last 7 days');
    expect(body).not.toContain('12-13');
    expect(body).toContain('12-14');
  });

  it('keeps the value of each kind of filter', () => {
    const filters = [
      { ...field, name: 'since', kind: 'time', value: '2026-01-02T00:00' },
      { ...field, name: 'level', kind: 'choice', value: 'error', choices: ['info', 'error'], any: true },
      { ...field, name: 'size', kind: 'choice', value: '50', choices: ['50'] },
      { ...field, name: 'event', kind: 'suggest', value: 'job.*', choices: ['job.done'] },
    ];
    const body = show('/logs', { filters });
    for (const text of ['value="2026-01-02T00:00"', '<option value="error" selected', '<option value="50" selected', 'value="job.*"'])
      expect(body).toContain(text);
    expect(count(body, '>All')).toBe(1);
  });
});

describe('the app', () => {
  it('asks again only while something moves', () => {
    const asks = (path: string, data: object) => pageOf(path)?.poll?.(data) ?? false;
    expect([asks('/progress', {}), asks('/run/r1', { jobs: [job] }), asks('/inspector', { state: 'starting' })]).toEqual([true, true, true]);
    expect([asks('/runs', {}), asks('/run/r1', {}), asks('/inspector', { state: 'on' })]).toEqual([false, false, false]);
  });

  it('knows the data address of each page', () => {
    expect(Object.keys(PAGES).map((path) => pageOf(path)?.api)).toEqual(
      ['overview', 'progress', 'runs', 'logs', 'metrics', 'sql', 'config', 'inspector'].map((name) => `/api/${name}`),
    );
    expect(pageOf('/run/a%2Fb')?.api).toBe('/api/run/a%2Fb');
    expect(pageOf('/nothing')).toBeUndefined();
  });

  it('has no inline style and no HTML from data', () => {
    for (const name of readdirSync(import.meta.dirname).filter((name) => name.endsWith('.svelte')))
      expect(readFileSync(`${import.meta.dirname}/${name}`, 'utf8')).not.toMatch(/\sstyle=|\sstyle:|\{@html/);
  });
});
