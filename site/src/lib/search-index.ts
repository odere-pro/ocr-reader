import type { BlockNode, MarkdownTree } from '@odere-pro/ui-components-kit-markdown';
import { textOf } from './parts';
import type { Entry } from './search';

export type Source = {
  title: string;
  description: string;
  group: string;
  href: string;
  tree: MarkdownTree;
};

const cells = (rows: readonly { text: string }[][]): string =>
  rows.map((row) => row.map(({ text }) => text).join(' ')).join(' ');

function blockText(node: BlockNode): string {
  switch (node.type) {
    case 'heading':
      return node.label;
    case 'paragraph':
    case 'plain':
      return textOf(node.children);
    case 'list':
      return node.items.map(({ children }) => blocksText(children)).join(' ');
    case 'quote':
    case 'callout':
      return blocksText(node.children);
    case 'table':
      return cells([node.head, ...node.rows]);
    case 'dataTable':
      return node.csv;
    case 'diff':
    case 'codeBlock':
      return node.text;
    case 'figure':
      return `${node.alt} ${node.caption}`;
    default:
      return '';
  }
}

const blocksText = (nodes: readonly BlockNode[]): string => nodes.map(blockText).join(' ');

export function entriesOf({ title, description, group, href, tree }: Source): Entry[] {
  const sections = new Set(tree.sections.map(({ id }) => id));
  const entries: Entry[] = [{ label: title, context: group, href, text: description, page: true }];
  for (const node of tree.children) {
    if (node.type === 'heading' && node.level === 1) continue;
    if (node.type === 'heading' && sections.has(node.id))
      entries.push({
        label: node.label,
        context: title,
        href: `${href}#${node.id}`,
        text: '',
        page: false,
      });
    else {
      const last = entries[entries.length - 1];
      if (last !== undefined)
        last.text = `${last.text} ${blockText(node)}`.replace(/\s+/g, ' ').trim();
    }
  }
  return entries;
}
