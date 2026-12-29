export type Cell =
  | string
  | { code: string }
  | { command: string }
  | { label: string; href: string }
  | { badge: string; tone: 'pass' | 'fail' | 'warn' | 'neutral' };
export type Note = { term: string; text: string };
export type Row = { id?: string; values?: string; cells: Cell[]; notes?: Note[] };

const slug = (text: string): string =>
  text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

export const commandId = (name: string): string => `command-${slug(name)}`;
export const caseId = (id: string): string => `case-${slug(id)}`;
export const questionId = (id: string): string => slug(id);

export const cellText = (cell: Cell): string => {
  if (typeof cell === 'string') return cell;
  if ('code' in cell) return cell.code;
  if ('command' in cell) return cell.command;
  return 'badge' in cell ? cell.badge : cell.label;
};
