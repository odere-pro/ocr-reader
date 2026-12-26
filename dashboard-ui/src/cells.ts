import type { Cell, TableData } from './types.ts';

const TONES: Record<string, 'pass' | 'fail' | 'warn'> = {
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
const SHORT = 80;

export const toneOf = (word: string) => TONES[word] ?? 'neutral';
const runLink = (run: string, label = run) => ({ href: `/run/${encodeURIComponent(run)}`, label });
const columns = (...names: string[]) => names.map((name) => ({ name, help: '' }));

export const shown = (name: string, cell: Cell): Exclude<Cell, number | boolean | null> => {
  if (cell === null) return '–';
  if (typeof cell === 'object') return cell;
  if (typeof cell === 'number' && !Number.isInteger(cell))
    return cell.toLocaleString('en-US', Math.abs(cell) < 1 ? { maximumSignificantDigits: 4 } : { maximumFractionDigits: 2 });
  const text = String(cell);
  if (text && name === 'run_id') return runLink(text);
  if (text && typeof cell === 'string' && WORD_COLUMNS.includes(name)) return { badge: text };
  return text.length > SHORT ? { open: `${text.slice(0, SHORT / 2)}…`, text } : text;
};

export const isNumeric = ({ rows }: TableData, column: number) =>
  rows.some((row) => typeof row[column] === 'number') &&
  rows.every((row) => row[column] === null || typeof row[column] === 'number');

export const jobTable = (jobs: any[], csrf: string): TableData => ({
  keys: jobs.map((job) => job.run_id),
  columns: columns('File', 'Step', 'Progress', 'Now', 'Elapsed', 'Last event', 'State', 'Action'),
  rows: jobs.map((job) => [
    runLink(job.run_id, job.filename || job.run_id),
    job.stage,
    job.fraction === null ? null : { done: job.pages_done ?? 0, of: job.pages_total ?? 1 },
    job.now || null,
    job.elapsed,
    job.quiet,
    { badge: job.state },
    job.state === 'cancelling' ? '' : { action: '/progress/cancel', label: 'Cancel', csrf, run_id: job.run_id },
  ]),
});

export const eventTable = (events: any[]): TableData => ({
  keys: events.map((event) => event.id),
  columns: columns('Time', 'Level', 'Event', 'Run', 'Summary'),
  rows: events.map(({ ts, level, event, run_id, job_id, summary, fields }) => [
    ts,
    { badge: level },
    { open: event, text: job_id ? `Job: ${job_id}\n${fields}` : fields },
    run_id ? runLink(run_id) : null,
    { note: summary },
  ]),
});
