import { readFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';

const VIEW_BOX = /viewBox="0 0 (\d+) (\d+)"/;

export function sizeOf(svg: string): { width: number; height: number } {
  const [, width, height] = VIEW_BOX.exec(svg) ?? [];
  if (width === undefined || height === undefined) throw new Error('the diagram has no viewBox');
  return { width: Number(width), height: Number(height) };
}

export const diagramSize = (address: string) =>
  sizeOf(readFileSync(resolve('../docs/diagrams', basename(address)), 'utf8'));
