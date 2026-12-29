import { globSync, readFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';

const FOLDER = resolve('../docs/diagrams');
const PAINT = /\s(fill|stroke)="([^"]*)"/g;
const TAG = /<[a-z][^>]*>/g;
const KEPT = /^(?:none|url\(.*\))$/;
const BOX = /<text[^>]*font-weight="(?:600|700)"[^>]*>([^<]+)<\/text>/g;

export const COLOURS: Record<string, string> = {
  '#121212': 'page',
  '#171717': 'box',
  '#1f1f1f': 'group',
  '#ededed': 'text',
  '#8a8a8a': 'muted',
  '#4d4d4d': 'line',
  '#5fbf87': 'core',
  '#6cc5c0': 'route',
  '#e5675f': 'fault',
  '#b39ddb': 'model',
  '#212f27': 'core-wash',
  '#232f2f': 'route-wash',
  '#2d2a32': 'model-wash',
  '#342221': 'fault-wash',
};

function paintTag(tag: string): string {
  const names: string[] = [];
  const rest = tag.replace(PAINT, (paint, name: string, colour: string) => {
    if (KEPT.test(colour)) return paint;
    const known = COLOURS[colour.toLowerCase()];
    if (known === undefined) throw new Error(`the diagram colour ${colour} has no name`);
    names.push(`${name}-${known}`);
    return '';
  });
  if (names.length === 0) return tag;
  return rest.replace(/^<[a-z]+/, (start) => `${start} class="${names.join(' ')}"`);
}

export const paint = (svg: string, name: string): string =>
  svg
    .replace(TAG, paintTag)
    .replace(/<title>[^<]*<\/title>\s*/, '')
    .replace(/ id="([^"]+)"/g, ` id="${name}-$1"`)
    .replace(/url\(#([^)]+)\)/g, `url(#${name}-$1)`);

export const diagramNames = (): string[] =>
  globSync('*.svg', { cwd: FOLDER })
    .map((file) => basename(file, '.svg'))
    .sort();

export const diagramName = (address: string): string => basename(address, '.svg');

export const readDiagram = (name: string): string =>
  readFileSync(resolve(FOLDER, `${basename(name)}.svg`), 'utf8');

export const boxesOf = (svg: string): string[] => [
  ...new Set([...svg.matchAll(BOX)].map((match) => (match[1] ?? '').trim())),
];
