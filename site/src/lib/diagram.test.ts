import { globSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { LIGHT, diagramSize, lightOf, sizeOf } from './diagram';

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

describe('lightOf', () => {
  it('gives each dark colour its light colour', () => {
    expect(lightOf('<rect fill="#121212" stroke="#EDEDED"/>')).toBe(
      `<rect fill="${LIGHT['#121212']}" stroke="${LIGHT['#ededed']}"/>`,
    );
  });

  it('keeps the address of a marker', () => {
    expect(lightOf('<path marker-end="url(#a)"/>')).toBe('<path marker-end="url(#a)"/>');
  });

  it('stops on a colour with no light colour', () => {
    expect(() => lightOf('<rect fill="#abcdef"/>')).toThrow('#abcdef');
    expect(() => lightOf('<rect fill="#abc"/>')).toThrow('#abc');
    expect(() => lightOf('<rect fill="white"/>')).toThrow('white');
  });

  it('leaves no dark colour in a diagram of the repo', () => {
    const names = globSync('*.svg', { cwd: '../docs/diagrams' });
    expect(names.length).toBeGreaterThan(0);
    const light = new Set(Object.values(LIGHT));
    for (const name of names) {
      const svg = lightOf(readFileSync(`../docs/diagrams/${name}`, 'utf8'));
      const colours = svg.match(/#[0-9a-f]{6}\b/gi) ?? [];
      expect(colours.length).toBeGreaterThan(0);
      expect(colours.filter((colour) => !light.has(colour))).toEqual([]);
    }
  });
});
