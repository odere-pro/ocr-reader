import { execFileSync } from 'node:child_process';
import { statSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  groupSections,
  parseMarkdown,
  type BlockNode,
  type MarkdownTree,
} from '@odere-pro/ui-components-kit-markdown';
import { getCollection } from 'astro:content';
import { readData } from './data';
import { groupDocs, type Doc } from './docs-nav';
import { BASE, docPath, linksOf, partUrl, PART_FOLDER, REPO, type Kind } from './links';
import { partOf, PARTS, type Part } from './parts';

export type DocSection = { id: string; label: string; children: BlockNode[] };
export type DocPage = Doc & { href: string; intro: BlockNode[]; sections: DocSection[] };

const ROOT = resolve('..');

function once<T>(make: () => T): () => T {
  let made: { value: T } | undefined;
  return () => {
    if (made === undefined || import.meta.env.DEV) made = { value: make() };
    return made.value;
  };
}

const kindOf = (path: string): Kind => {
  const found = statSync(resolve(ROOT, path), { throwIfNoEntry: false });
  if (found === undefined) return null;
  return found.isDirectory() ? 'dir' : 'file';
};

const read = (file: string, text: string): MarkdownTree => {
  const tree = parseMarkdown(text, { resolve: linksOf(file, kindOf) });
  if (tree.title === '') throw new Error(`${file} has no title`);
  if (tree.notes.length > 0) throw new Error(`${file} has footnotes, and the site draws none`);
  return tree;
};

export const readInline = (file: string, text: string): BlockNode[] =>
  parseMarkdown(text, { resolve: linksOf(file, kindOf) }).children;

export const site = readData('site');

export function placeUrl(place: string): string {
  const [name = '', anchor] = place.split('#');
  if (!PARTS.includes(name)) return linksOf('README.md', kindOf)(place);
  return `${partUrl(name)}${anchor === undefined ? '' : `#${anchor}`}`;
}

export const siteParts = once(async (): Promise<Part[]> => {
  const bodies = new Map((await getCollection('parts')).map(({ id, body = '' }) => [id, body]));
  if (bodies.size !== PARTS.length) throw new Error('parts.ts does not list each part file');
  return PARTS.map((name) => {
    const body = bodies.get(`${name}.md`);
    if (body === undefined) throw new Error(`parts.ts names a missing part: ${name}`);
    return partOf(name, body, read(`${PART_FOLDER}/${name}.md`, body));
  });
});

const isTitle = (node: BlockNode): boolean => node.type === 'heading' && node.level === 1;

export const docPages = once(async (): Promise<DocPage[]> => {
  const entries = await getCollection('docs');
  return entries.map(({ id, body = '', data }) => {
    const file = `docs/${id}`;
    const tree = read(file, body);
    const groups = groupSections(tree.children.filter((node) => !isTitle(node)));
    return {
      file,
      href: `${BASE}${docPath(file)}`,
      title: tree.title,
      description: data.description,
      intro: groups.flatMap(({ heading, children }) => (heading === undefined ? children : [])),
      sections: groups.flatMap(({ heading, children }) =>
        heading === undefined ? [] : [{ id: heading.id, label: heading.label, children }],
      ),
    };
  });
});

export const docGroups = once(async () => groupDocs(await docPages()));

const git = (...words: string[]): string =>
  execFileSync('git', words, { cwd: ROOT, encoding: 'utf8' }).trim();

export const version = once(() => {
  const commit = git('rev-parse', 'HEAD');
  return {
    text: 'Built from commit {version} of {date}',
    label: commit.slice(0, 7),
    href: `${REPO}/commit/${commit}`,
    date: git('show', '-s', '--format=%cs', 'HEAD'),
  };
});
