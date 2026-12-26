import { globSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { diagramSize, sizeOf } from './diagram';

describe('sizeOf', () => {
  it('reads the size from the view box', () => {
    expect(sizeOf('<svg viewBox="0 0 1400 1050">')).toEqual({ width: 1400, height: 1050 });
  });

  it('stops on a picture with no view box', () => {
    expect(() => sizeOf('<svg>')).toThrow('viewBox');
  });
});

describe('diagramSize', () => {
  it('finds a size for each diagram of the repo', () => {
    const names = globSync('*.svg', { cwd: '../docs/diagrams' });
    expect(names.length).toBeGreaterThan(0);
    for (const name of names) expect(diagramSize(`/any/${name}`).height).toBeGreaterThan(0);
  });
});
