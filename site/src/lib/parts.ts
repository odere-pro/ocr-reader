import type { BlockNode, InlineNode, MarkdownTree } from '@odere-pro/ui-components-kit-markdown';
import { groupSections } from '@odere-pro/ui-components-kit-markdown';

export type PartSection = { id: string; label: string; number: string; children: BlockNode[] };
export type Part = {
  name: string;
  number: string;
  title: string;
  lead: string;
  minutes: number;
  intro: BlockNode[];
  sections: PartSection[];
};

const WORDS_PER_MINUTE = 200;
const WIDGET = /^\{\{([a-z-]+)\}\}$/;
export const MAX_WORDS = 450;

export const PARTS = ['idea', 'run', 'architecture', 'reference', 'questions', 'data', 'privacy'];

const wordsIn = (text: string): number => text.split(/\s+/).filter(Boolean).length;

export const proseWords = (body: string): number =>
  wordsIn(body.replace(/```[\s\S]*?```/g, '').replace(/^\|.*$/gm, ''));

export const minutes = (body: string): number =>
  Math.max(1, Math.round(wordsIn(body) / WORDS_PER_MINUTE));

export const textOf = (nodes: readonly InlineNode[]): string =>
  nodes
    .map((node) => {
      if ('children' in node) return textOf(node.children);
      return 'text' in node ? node.text : ' ';
    })
    .join('');

export const widgetOf = (node: BlockNode): string | undefined =>
  node.type === 'paragraph' ? WIDGET.exec(textOf(node.children).trim())?.[1] : undefined;

export function partOf(name: string, body: string, tree: MarkdownTree): Part {
  const [title, lead, ...rest] = tree.children;
  if (title?.type !== 'heading' || title.level !== 1 || lead?.type !== 'paragraph')
    throw new Error(`the part ${name} must start with a title and one lead sentence`);
  const words = proseWords(body);
  if (words > MAX_WORDS)
    throw new Error(`the part ${name} has ${words} words of prose, more than ${MAX_WORDS}`);
  const number = String(PARTS.indexOf(name) + 1);
  const groups = groupSections(rest);
  return {
    name,
    number,
    title: tree.title,
    lead: textOf(lead.children),
    minutes: minutes(body),
    intro: groups.flatMap(({ heading, children }) => (heading === undefined ? children : [])),
    sections: groups
      .flatMap(({ heading, children }) => (heading === undefined ? [] : [{ heading, children }]))
      .map(({ heading: { id, label }, children }, index) => ({
        id,
        label,
        number: `${number}.${index + 1}`,
        children,
      })),
  };
}
