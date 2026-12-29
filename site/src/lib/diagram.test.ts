import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { readData } from './data';
import { boxesOf, COLOURS, diagramNames, paint, readDiagram } from './diagram';

const KEYS = readData('diagrams');

describe('paint', () => {
  it('gives each colour a class and keeps the other attributes', () => {
    expect(paint('<rect x="1" fill="#171717" stroke="#5FBF87"/>', 'a')).toBe(
      '<rect class="fill-box stroke-core" x="1"/>',
    );
    expect(paint('<path fill="none"/>', 'a')).toBe('<path fill="none"/>');
  });

  it('gives each id the name of the diagram', () => {
    expect(paint('<marker id="r"/><path marker-end="url(#r)"/>', 'flow')).toBe(
      '<marker id="flow-r"/><path marker-end="url(#flow-r)"/>',
    );
  });

  it('stops on a colour with no name', () => {
    expect(() => paint('<rect fill="#abcdef"/>', 'a')).toThrow('#abcdef');
    expect(() => paint('<rect fill="white"/>', 'a')).toThrow('white');
  });

  it('has a style for each name', () => {
    const css = readFileSync('src/diagram.css', 'utf8');
    for (const name of new Set(Object.values(COLOURS))) expect(css).toContain(`-${name}`);
  });

  it.each(diagramNames())('leaves no fixed colour in %s', (name) => {
    expect(paint(readDiagram(name), name)).not.toMatch(/#[0-9a-f]{6}\b/i);
  });
});

describe('the keys of the diagrams', () => {
  it('has a key for each diagram of the repo', () => {
    expect(Object.keys(KEYS).sort()).toEqual(diagramNames());
  });

  it.each(diagramNames())('names each box of %s and no other box', (name) => {
    const named = (KEYS[name] ?? []).flatMap(({ boxes }) => boxes);
    expect(named.slice().sort()).toEqual(boxesOf(readDiagram(name)).sort());
  });
});
