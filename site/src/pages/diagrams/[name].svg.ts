import { globSync, readFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';
import type { APIRoute } from 'astro';

const FOLDER = resolve('../docs/diagrams');

export const getStaticPaths = () =>
  globSync('*.svg', { cwd: FOLDER }).map((file) => ({ params: { name: basename(file, '.svg') } }));

export const GET: APIRoute = ({ params }) =>
  new Response(readFileSync(resolve(FOLDER, `${params['name']}.svg`), 'utf8'), {
    headers: { 'Content-Type': 'image/svg+xml' },
  });
