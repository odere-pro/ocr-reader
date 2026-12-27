import { globSync, readFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';

const FOLDER = resolve('../docs/diagrams');
const VIEW_BOX = /viewBox="0 0 (\d+) (\d+)"/;
const PAINT = /\b(fill|stroke|stop-color)="([^"]*)"/g;
const KEPT = /^(?:none|url\(.*\))$/;

export const LIGHT: Record<string, string> = {
  '#121212': '#f5f4f0',
  '#171717': '#ffffff',
  '#1f1f1f': '#ecebe7',
  '#ededed': '#0d0d0d',
  '#8a8a8a': '#5c5c5a',
  '#4d4d4d': '#a8a7a3',
  '#5fbf87': '#1f7a48',
  '#6cc5c0': '#17736e',
  '#e5675f': '#b3261e',
  '#b39ddb': '#6b4fa3',
  '#212f27': '#e3f3e9',
  '#232f2f': '#e0f1f0',
  '#2d2a32': '#ece6f5',
  '#342221': '#fbe9e7',
};

export function sizeOf(svg: string): { width: number; height: number } {
  const [, width, height] = VIEW_BOX.exec(svg) ?? [];
  if (width === undefined || height === undefined) throw new Error('the diagram has no viewBox');
  return { width: Number(width), height: Number(height) };
}

export const lightOf = (svg: string): string =>
  svg.replace(PAINT, (paint, name: string, colour: string) => {
    if (KEPT.test(colour)) return paint;
    const light = LIGHT[colour.toLowerCase()];
    if (light === undefined) throw new Error(`the diagram colour ${colour} has no light colour`);
    return `${name}="${light}"`;
  });

export const diagramNames = (): string[] =>
  globSync('*.svg', { cwd: FOLDER }).map((file) => basename(file, '.svg'));

export const readDiagram = (name: string): string =>
  readFileSync(resolve(FOLDER, `${basename(name)}.svg`), 'utf8');

export const lightAddress = (address: string): string => address.replace(/\.svg$/, '.light.svg');

export const diagramSize = (address: string) => sizeOf(readDiagram(basename(address, '.svg')));
