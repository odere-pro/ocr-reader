import type { BlockNode, InlineNode, MarkdownTree } from '@odere-pro/ui-components-kit-markdown';

export type Part = {
  id: string;
  number: string;
  label: string;
  title: string;
  lead: string;
  minutes: number;
  sections: MarkdownTree['sections'];
};
export type PartSource = {
  name: string;
  label: string;
  number: string;
  body: string;
  tree: MarkdownTree;
};

const WORDS_PER_MINUTE = 200;
const WIDGET = /^\{\{([a-z-]+)\}\}$/;

export const PARTS = [
  { name: 'idea', label: 'Idea' },
  { name: 'how-it-works', label: 'How it works' },
  { name: 'try-it', label: 'Try it' },
  { name: 'architecture', label: 'Architecture' },
  { name: 'privacy', label: 'Privacy and limits' },
  { name: 'docs', label: 'Docs' },
  { name: 'faq', label: 'FAQ' },
];

export const minutes = (text: string): number =>
  Math.max(1, Math.round(text.split(/\s+/).filter(Boolean).length / WORDS_PER_MINUTE));

export const textOf = (nodes: readonly InlineNode[]): string =>
  nodes
    .map((node) => {
      if ('children' in node) return textOf(node.children);
      return 'text' in node ? node.text : ' ';
    })
    .join('');

export const widgetOf = (node: BlockNode): string | undefined =>
  node.type === 'paragraph' ? WIDGET.exec(textOf(node.children).trim())?.[1] : undefined;

export function splitPart(source: PartSource): { part: Part; children: BlockNode[] } {
  const { name, label, number, body, tree } = source;
  const [title, lead, ...children] = tree.children;
  if (title?.type !== 'heading' || title.level !== 1 || lead?.type !== 'paragraph')
    throw new Error(`the part ${name} must start with a title and one lead sentence`);
  const part = {
    id: `part-${name}`,
    number,
    label,
    title: tree.title,
    lead: textOf(lead.children),
    minutes: minutes(body),
    sections: tree.sections,
  };
  return { part, children };
}
