import type { Cell, TableData } from '../types.ts';

export type Tone = 'pass' | 'fail' | 'warn' | 'neutral';

const TONES: Record<string, Tone> = {
  ok: 'pass',
  running: 'pass',
  needs_review: 'warn',
  warning: 'warn',
  stalled: 'warn',
  failed: 'fail',
  error: 'fail',
  critical: 'fail',
};
const WORD_COLUMNS = ['status', 'health', 'level', 'state', 'outcome'];

export const toneOf = (word: string): Tone => TONES[word] ?? 'neutral';

export const isWord = (column: string, cell: Cell): cell is string =>
  WORD_COLUMNS.includes(column) && typeof cell === 'string' && cell !== '';

export const showCell = (cell: Cell): string => {
  if (cell === null) return '–';
  if (typeof cell !== 'number') return String(cell);
  if (Number.isInteger(cell)) return String(cell);
  const digits = Math.abs(cell) < 1 ? { maximumSignificantDigits: 4 } : { maximumFractionDigits: 2 };
  return cell.toLocaleString('en-US', digits);
};

export const numericColumns = (table: TableData): Set<number> =>
  new Set(
    table.columns
      .map((_, column) => column)
      .filter(
        (column) =>
          table.rows.some((row) => typeof row[column] === 'number') &&
          table.rows.every((row) => row[column] === null || typeof row[column] === 'number'),
      ),
  );

export const runHref = (run: string): string => `/run/${encodeURIComponent(run)}`;
