import type { BlockNode } from '@odere-pro/ui-components-kit-markdown';
import type { DocPage } from './content';
import type { Data } from './data';
import { partUrl } from './links';
import { textOf, widgetOf, type Part } from './parts';
import { caseId, commandId, questionId } from './rows';
import type { Entry } from './search';

export type Source = {
  parts: Part[];
  docs: { label: string; docs: DocPage[] }[];
  commands: Data<'commands'>;
  cli: Data<'cli'>;
  questions: Data<'questions'>;
  cases: Data<'cases'>;
};

const cells = (rows: readonly { text: string }[][]): string =>
  rows.map((row) => row.map(({ text }) => text).join(' ')).join(' ');

function blockText(node: BlockNode): string {
  if (widgetOf(node) !== undefined) return '';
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
      return node.alt;
    default:
      return '';
  }
}

export const blocksText = (nodes: readonly BlockNode[]): string =>
  nodes.map(blockText).join(' ').replace(/\s+/g, ' ').trim();

export function entriesOf({ parts, docs, commands, cli, questions, cases }: Source): Entry[] {
  const reference = partUrl('reference');
  return [
    ...parts.flatMap(({ name, title, lead, intro, sections }): Entry[] => [
      {
        kind: 'part',
        label: title,
        context: 'Part',
        href: partUrl(name),
        text: `${lead} ${blocksText(intro)}`,
      },
      ...sections.map(({ id, label, children }): Entry => ({
        kind: 'section',
        label,
        context: title,
        href: `${partUrl(name)}#${id}`,
        text: blocksText(children),
      })),
    ]),
    ...[...cli, ...commands].map(({ name, what }): Entry => ({
      kind: 'command',
      label: name,
      context: what,
      href: `${reference}#${commandId(name)}`,
      text: '',
    })),
    ...questions.map(({ id, question, answer }): Entry => ({
      kind: 'question',
      label: `${id}: ${question}`,
      context: 'Questions',
      href: `${partUrl('questions')}#${questionId(id)}`,
      text: answer,
    })),
    ...cases.map(({ id, format, expected }): Entry => ({
      kind: 'case',
      label: id,
      context: format,
      href: `${partUrl('data')}#${caseId(id)}`,
      text: expected,
    })),
    ...docs.flatMap(({ label: group, docs: pages }) =>
      pages.flatMap(({ title, description, href, intro, sections }): Entry[] => [
        {
          kind: 'document',
          label: title,
          context: group,
          href,
          text: `${description} ${blocksText(intro)}`,
        },
        ...sections.map(({ id, label, children }): Entry => ({
          kind: 'document',
          label,
          context: title,
          href: `${href}#${id}`,
          text: blocksText(children),
        })),
      ]),
    ),
  ];
}
