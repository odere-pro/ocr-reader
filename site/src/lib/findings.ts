import type { Data } from './data';

type Results = Data<'results'>;
type Result = Results['results'][number];
export type Finding = { name: string; result: string; goal: string; text: string };

const resultOf = ({ results }: Results, name: string): Result => {
  const found = results.find((row) => row.name === name);
  if (found === undefined) throw new Error(`results.json has no result ${name}`);
  return found;
};

const TILES = [
  { result: 'amounts_exact', name: 'Amounts read exactly', detail: 'Files that need no model' },
  { result: 'silent_error_free', name: 'No wrong row marked ok', detail: 'Parses of all files' },
  {
    result: 'zero_model_calls',
    name: 'Read with no model call',
    detail: 'Files that code can read',
  },
  { result: 'pass_rate', name: 'Test parses that pass', detail: 'All files, scans and photos too' },
];

export const tiles = (results: Results) =>
  TILES.map(({ result, name, detail }) => {
    const { value, goal, verdict, tone, total } = resultOf(results, result);
    const isAll = goal === 'at least 1' && total !== null;
    const base = goal === 'none' ? {} : { base: isAll ? 'Goal: all' : `Goal: ${goal}` };
    return { name, value, detail, ...base, verdict: { label: verdict, tone } };
  });

const FAILURES: Record<string, Omit<Finding, 'result'>> = {
  injection_rows_exact: {
    name: 'Orders hidden in a statement',
    goal: 'All',
    text: 'A test file holds a line that tries to give the model an order. A parse passes only when each row is exact.',
  },
  p95_latency_s: {
    name: 'Slowest parses (95th percentile)',
    goal: 'at most 3 s',
    text: 'The goal fits files that need no model. The local model needs minutes for a scan or a photo.',
  },
  silent_error_free: {
    name: 'Parses with no wrong row marked ok',
    goal: 'All',
    text: 'A wrong row must always send the file to review.',
  },
};

export const failures = ({ results }: Results): Finding[] =>
  results
    .filter(({ tone }) => tone === 'fail')
    .map(({ name, value, number, total }) => {
      const words = FAILURES[name];
      if (words === undefined) throw new Error(`findings.ts has no text for ${name}`);
      return { ...words, result: total === null ? `${Math.round(number)} s` : value };
    });

export const weakSpots = (results: Results): Finding[] => [
  {
    name: 'Exact descriptions from files that the model read',
    result: resultOf(results, 'description_exact_model').value,
    goal: 'Not set',
    text: 'The checks can prove amounts and dates. They cannot prove a letter in a name, so a page with no text layer goes to review.',
  },
  {
    name: 'Reviews that found a wrong row',
    result: resultOf(results, 'review_precision').value,
    goal: 'Not set',
    text: 'The other files in review were right. A person checks more files than needed.',
  },
];
