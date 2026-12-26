import { readFileSync, statSync } from 'node:fs';
import { resolve } from 'node:path';
import { getCollection } from 'astro:content';
import { parseMarkdown, type BlockNode, type MarkdownTree } from '@odere-pro/ui-components-kit-markdown';
import { groupDocs, type Doc } from './docs-nav';
import { linksOf, type Kind } from './links';
import { PARTS, splitPart, type Part } from './parts';
import { readResults } from './results';

export type DocPage = Doc & { tree: MarkdownTree };
export type HomePart = Part & { tree: MarkdownTree };

const ROOT = resolve('..');

const kindOf = (path: string): Kind => {
  const found = statSync(resolve(ROOT, path), { throwIfNoEntry: false });
  if (found === undefined) return null;
  return found.isDirectory() ? 'dir' : 'file';
};

const read = (file: string, text: string): MarkdownTree =>
  parseMarkdown(text, { resolve: linksOf(file, kindOf) });

export const results = readResults(readFileSync(resolve(ROOT, 'eval/RESULTS.md'), 'utf8'));

export async function docPages(): Promise<DocPage[]> {
  const entries = await getCollection('docs');
  return entries.map(({ id, body = '', data }) => {
    const file = `docs/${id}`;
    const tree = read(file, body);
    if (tree.title === '') throw new Error(`${file} has no title`);
    return { file, title: tree.title, description: data.description, tree };
  });
}

export const docGroups = async () => groupDocs(await docPages());

export async function homeParts(): Promise<HomePart[]> {
  const bodies = new Map((await getCollection('parts')).map(({ id, body = '' }) => [id, body]));
  if (bodies.size !== PARTS.length) throw new Error('parts.ts does not list each part file');
  return PARTS.map(({ name, label }, index) => {
    const body = bodies.get(`${name}.md`);
    if (body === undefined) throw new Error(`parts.ts names a missing part: ${name}`);
    const tree = read(`site/src/content/parts/${name}.md`, body);
    const { part, children } = splitPart({ name, label, number: String(index + 1), body, tree });
    return { ...part, tree: { ...tree, children: children as BlockNode[] } };
  });
}
