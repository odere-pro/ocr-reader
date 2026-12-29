export type Metric = {
  name: string;
  value: number;
  hits?: number;
  total?: number;
  status: string;
};
export type Results = {
  date: string;
  model: string;
  cases: number;
  runs: number;
  passed: boolean;
  metrics: Map<string, Metric>;
};
export type Finding = { name: string; result: string; goal: string; text: string };

const SOURCE = 'eval/RESULTS.md';
const COUNT = /^([\d.]+)(?: = (\d+) of (\d+))?/;
const FACTS = {
  date: /^- Date: (\d{4}-\d{2}-\d{2})/m,
  model: /^- Model: (\S+)/m,
  cases: /^- Cases: (\d+) /m,
  runs: /^- Cases: .*, (\d+) runs each/m,
  overall: /^- Overall: (\w+)/m,
};

const fact = (text: string, name: keyof typeof FACTS): string => {
  const found = FACTS[name].exec(text)?.[1];
  if (found === undefined) throw new Error(`${SOURCE} has no ${name}`);
  return found;
};

function metricOf(line: string): Metric[] {
  const cells = line.split('|').map((cell) => cell.trim());
  const [, name = '', , , value = '', status = ''] = cells;
  const [, number, hits, total] = COUNT.exec(value) ?? [];
  if (number === undefined) return [];
  const counts = hits === undefined ? {} : { hits: Number(hits), total: Number(total) };
  return [{ name, value: Number(number), ...counts, status }];
}

export function readResults(text: string): Results {
  const table = text.split(/^## Thresholds$/m)[1]?.split(/^## /m)[0] ?? '';
  const rows = table.split('\n').flatMap(metricOf);
  const facts = {
    date: fact(text, 'date'),
    model: fact(text, 'model'),
    cases: Number(fact(text, 'cases')),
    runs: Number(fact(text, 'runs')),
    passed: fact(text, 'overall') === 'PASS',
  };
  if (rows.length === 0) throw new Error(`${SOURCE} has no thresholds`);
  return { ...facts, metrics: new Map(rows.map((metric) => [metric.name, metric])) };
}

const metric = (results: Results, name: string): Metric => {
  const found = results.metrics.get(name);
  if (found === undefined) throw new Error(`${SOURCE} has no metric ${name}`);
  return found;
};

const counts = ({ name, hits, total }: Metric): { hits: number; total: number } => {
  if (hits === undefined || total === undefined)
    throw new Error(`${SOURCE} has no count for ${name}`);
  return { hits, total };
};

const share = ({ hits, total }: { hits: number; total: number }): string =>
  `${hits.toLocaleString('en-US')} of ${total.toLocaleString('en-US')}`;

const shareOf = (results: Results, name: string): string => share(counts(metric(results, name)));

export const tiles = (results: Results) => {
  const { hits, total } = counts(metric(results, 'silent_error_free'));
  return [
    {
      name: 'Amounts read exactly',
      value: shareOf(results, 'amounts_exact'),
      detail: 'From files that need no model',
      base: 'Goal: all',
    },
    {
      name: 'Wrong rows marked ok',
      value: share({ hits: total - hits, total }),
      detail: 'Parses with a truth file, scans and photos too',
      base: 'Goal: none',
    },
    {
      name: 'Read with no model call',
      value: shareOf(results, 'zero_model_calls'),
      detail: 'Parses of files that must not call a model',
      base: 'Goal: all',
    },
  ];
};

const FAILURES: Record<string, Omit<Finding, 'result'>> = {
  injection_rows_exact: {
    name: 'Orders hidden in a statement',
    goal: 'All',
    text: 'Two test files hold a line that tries to give the model an order. A parse passes only when each row is exact.',
  },
  p95_latency_s: {
    name: 'Slowest parses (95th percentile)',
    goal: '3 s or less',
    text: 'The goal fits files that need no model. The local model needs minutes for a scan or a photo.',
  },
  silent_error_free: {
    name: 'Parses with no wrong row marked ok',
    goal: 'All',
    text: 'A wrong row must always send the file to review.',
  },
};

export function failures(results: Results): Finding[] {
  return [...results.metrics.values()]
    .filter(({ status }) => status === 'FAIL')
    .map((found) => {
      const words = FAILURES[found.name];
      if (words === undefined) throw new Error(`results.ts has no text for ${found.name}`);
      const seconds = `${Math.round(found.value)} s`;
      return { ...words, result: found.total === undefined ? seconds : share(counts(found)) };
    });
}

export const weakSpots = (results: Results): Finding[] => [
  {
    name: 'Exact descriptions from model-read files',
    result: shareOf(results, 'description_exact_model'),
    goal: 'Not set',
    text: 'The checks can prove amounts and dates. They cannot prove a letter in a name, so a page with no text layer goes to review.',
  },
  {
    name: 'Reviews that found a wrong row',
    result: shareOf(results, 'review_precision'),
    goal: 'Not set',
    text: 'The other files in review were right. A person checks more files than needed.',
  },
];
