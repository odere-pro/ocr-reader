import { readdirSync, readFileSync } from 'node:fs';
import { describe, expect, it, vi } from 'vitest';
import { load } from './data.ts';
import { NAV, routeOf } from './routes.ts';

const sources = readdirSync(import.meta.dirname, { recursive: true, encoding: 'utf8' }).filter((name) =>
  name.endsWith('.svelte'),
);
const text = (name: string) => readFileSync(`${import.meta.dirname}/${name}`, 'utf8');
const answer = (reply: () => Promise<Response>) => vi.stubGlobal('fetch', vi.fn(reply));

describe('the page rules', () => {
  it.each(sources)('%s has no inline style and draws only kit icons as HTML', (name) => {
    expect(text(name)).not.toMatch(/\sstyle=|\sstyle:/);
    for (const [, value] of text(name).matchAll(/\{@html ([^}]*)\}/g)) expect(value).toMatch(/^[a-zA-Z]+(16|20)$/);
  });
});

describe('the routes', () => {
  it('has a page for each link of the navigation except the API page', () => {
    for (const { href } of NAV) if (href !== '/swagger') expect(routeOf(href), href).toBeDefined();
  });

  it('keeps the id of a run as it is in the address', () => {
    expect(routeOf('/run/a%2Fb')?.api).toBe('/api/run/a%2Fb');
    expect(routeOf('/nothing')).toBeUndefined();
  });

  it('asks again while a run is in progress', () => {
    expect(routeOf('/run/r1')?.poll?.({ jobs: [{}] })).toBe(true);
    expect(routeOf('/run/r1')?.poll?.({ jobs: [] })).toBe(false);
    expect(routeOf('/progress')?.poll?.({})).toBe(true);
    expect(routeOf('/runs')?.poll).toBeUndefined();
  });

  it('asks again while the inspector moves', () => {
    expect(routeOf('/inspector')?.poll?.({ state: 'starting' })).toBe(true);
    expect(routeOf('/inspector')?.poll?.({ state: 'on' })).toBe(false);
  });
});

describe('load', () => {
  it('gives the data, or one clear message', async () => {
    answer(async () => Response.json({ jobs: [] }));
    expect(await load('/api/x')).toEqual({ data: { jobs: [] } });
    answer(async () => new Response('', { status: 503 }));
    expect(await load('/api/x')).toEqual({ error: 'The run database cannot be read. Run a job first.' });
    answer(async () => {
      throw new TypeError('offline');
    });
    expect(await load('/api/x')).toHaveProperty('error');
    vi.unstubAllGlobals();
  });
});
