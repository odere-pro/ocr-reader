export type Cell = string | number | boolean | null;
export type Column = { name: string; help: string };
export type TableData = { columns: Column[]; rows: Cell[][] };
export type Tile = { name: string; value: string; detail: string };
export type Said = { ok: boolean; at: string; text: string };
export type LinkTo = { label: string; href: string | null };

export type Job = {
  run_id: string;
  filename: string | null;
  stage: string;
  now: string;
  pages_done: number | null;
  pages_total: number | null;
  fraction: number | null;
  elapsed: string;
  quiet: string;
  state: 'running' | 'stalled' | 'cancelling';
};

export type FilterField = {
  name: string;
  label: string;
  value: string;
  help: string;
  kind: 'text' | 'time' | 'choice' | 'suggest';
  choices: string[];
  any: boolean;
};

export type Listing = {
  filters: FilterField[];
  ignored: string[];
  slow: boolean;
  pager: LinkTo[];
  note: string;
};

export type LogEvent = {
  id: number;
  ts: string;
  level: string;
  event: string;
  run_id: string | null;
  job_id: string | null;
  summary: string;
  fields: string;
};

export type OverviewData = {
  csrf: string;
  tiles: Tile[];
  jobs: Job[];
  days: { day: string; jobs: number; straight_through_rate: number | null }[];
  services: TableData;
  recent: TableData;
};
export type MetricsData = {
  groups: { name: string; help: string; tiles: Tile[] }[];
  tables: { title: string; help: string; table: TableData }[];
};
export type ProgressData = { csrf: string; said: Said | null; jobs: Job[]; finished: TableData };
export type RunsData = Listing & { table: TableData };
export type LogsData = Listing & { events: LogEvent[] };
export type RunData = {
  csrf: string;
  run_id: string;
  finished: boolean;
  jobs: Job[];
  facts: TableData;
  pages: TableData;
  calls: TableData;
  events: LogEvent[];
  logs: string;
  metadata: string;
};
export type ConfigData = {
  csrf: string;
  available: boolean;
  source: string;
  change: string;
  can_check: boolean;
  said: Said | null;
  groups: { name: string; help: string; table: TableData }[];
};
export type InspectorData = {
  csrf: string;
  state: 'host' | 'off' | 'starting' | 'on' | 'stopping' | 'failed' | 'unavailable';
  text: string;
  url: string | null;
  action: 'on' | 'off' | null;
  said: Said | null;
};
export type SqlData = {
  query: string;
  tables: string[];
  views: string[];
  examples: { label: string; href: string }[];
  insights: { group: string; questions: { label: string; href: string }[] }[];
  error: string | null;
  note: string;
  table: TableData | null;
};
