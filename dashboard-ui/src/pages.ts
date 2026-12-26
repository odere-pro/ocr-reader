import { eventTable, jobTable } from './cells.ts';
import type { Block } from './types.ts';

type Given = Block | false | null | undefined;
type Page = {
  title: string;
  icon: string;
  lead: string;
  blocks: (data: any) => Given[];
  poll?: (data: any) => boolean;
};

const said = (said: any): Given => {
  if (!said) return null;
  const text = said.text || 'No details were given.';
  return said.ok
    ? { callout: { label: `Done at ${said.at}`, icon: 'check', text } }
    : { error: { message: text, detail: said.at } };
};
const jobs = ({ jobs, csrf }: any): Block => ({ table: jobTable(jobs, csrf), empty: 'No file is being read.' });

const listing = (action: string, data: any, rows: Block): Given[] => {
  const pager = data.pager.length > 0 && { pager: { links: data.pager, note: data.note } };
  return [
    ...data.ignored.map((line: string) => ({ callout: { label: `Ignored: ${line}`, icon: 'warning' } })),
    { form: { action, submit: 'Filter', clear: true, fields: data.filters } },
    pager,
    data.slow ? { error: { message: 'This search took too long. Choose a shorter time or fewer words.' } } : rows,
    (rows.table?.rows.length ?? 0) > 0 && pager,
  ];
};

const run = (data: any): Given[] => [
  { text: 'Run id: ', code: data.run_id },
  ...(data.finished
    ? [
        { title: 'Result', table: data.facts },
        { title: 'Pages', table: data.pages, empty: 'No pages were recorded.' },
        { title: 'Model calls', table: data.calls, empty: 'No model was called.' },
      ]
    : [{ callout: { label: 'Not finished: it is in progress, or it stopped.' } }, data.jobs.length > 0 && jobs(data)]),
  {
    title: 'Log events',
    link: { href: data.logs, label: 'Show in Logs' },
    table: eventTable(data.events),
    empty: 'No events.',
  },
  data.finished && { title: 'Metadata', ...(data.metadata ? { copy: data.metadata } : { text: 'No metadata was stored.' }) },
];

const sql = (data: any): Given[] => [
  {
    form: {
      action: '/sql',
      submit: 'Run the query',
      fields: [
        {
          name: 'q',
          label: 'Query',
          kind: 'sql',
          value: data.query,
          help: 'One SQL query for SQLite. Queries are read-only: they cannot change the data.',
        },
      ],
    },
  },
  data.error !== null && {
    error: { message: data.error || 'The query failed.', detail: 'Change the query, then run it again.' },
  },
  data.table && { title: 'Result', text: data.note, table: data.table, empty: 'The query gave no rows.' },
  {
    title: 'Ready questions',
    lists: [
      ...data.insights.map(({ group, questions }: any) => ({ title: group, items: questions })),
      { title: 'Examples', items: data.examples },
    ],
  },
  { title: 'Tables and views', lists: [{ title: 'Tables', items: data.tables }, { title: 'Views', items: data.views }] },
];

const config = (data: any): Given[] =>
  data.available
    ? [
        {
          text: `Source: ${data.source}. These are the settings as read by the dashboard at its start. Each server reads its own once. ${data.change}`,
        },
        data.can_check
          ? {
              title: 'Connection',
              ...said(data.said),
              post: { action: '/config/check', label: 'Check the connection', csrf: data.csrf, seal: true },
            }
          : { title: 'Connection', text: 'There is no model here (provider none). Scans and photos are not read.' },
        { title: 'MCP Inspector', link: { href: '/inspector', label: 'Turn the MCP Inspector on or off' } },
        ...data.groups.map(({ name, help, table }: any) => ({ title: name, text: help, table })),
      ]
    : [{ text: 'This dashboard was started without a config.' }];

const inspector = ({ text, said: last, url, action, csrf }: any): Given[] => [
  { text, live: true },
  said(last),
  url && { link: { href: url, label: 'Open the MCP Inspector', newTab: true } },
  action && { post: { action: `/inspector/${action}`, label: `Turn ${action}`, csrf, seal: action === 'on' } },
];

export const PAGES: Record<string, Page> = {
  '/': {
    title: 'Overview',
    icon: 'home',
    lead: 'How many files were read well, how fast, and what needs a look.',
    blocks: (data) => [
      { tiles: data.tiles },
      { title: 'In progress', ...jobs(data) },
      { title: 'Daily', days: data.days },
      { title: 'Services', table: data.services, empty: 'No server has reported yet.' },
      { title: 'Recent runs', table: data.recent, empty: 'No runs yet.' },
    ],
  },
  '/progress': {
    title: 'Progress',
    icon: 'clock',
    lead: 'Files being read right now. The page refreshes by itself.',
    poll: () => true,
    blocks: (data) => [
      said(data.said),
      { title: 'In progress', ...jobs(data) },
      { title: 'Last finished', table: data.finished, empty: 'No file is finished yet.' },
    ],
  },
  '/runs': {
    title: 'Runs',
    icon: 'document',
    lead: 'One line for each file that was read.',
    blocks: (data) => listing('/runs', data, { table: data.table, empty: 'No runs.' }),
  },
  '/logs': {
    title: 'Logs',
    icon: 'text_bullet_list_ltr',
    lead: 'Every event the app wrote, newest first.',
    blocks: (data) => listing('/logs', data, { table: eventTable(data.events), empty: 'No events.' }),
  },
  '/metrics': {
    title: 'Metrics',
    icon: 'data_bar_vertical',
    lead: 'All the numbers behind the overview.',
    blocks: (data) => [
      { link: { href: '/metrics.json', label: 'The numbers as JSON, for scripts' } },
      ...data.groups.map(({ name, help, tiles }: any) => ({ title: name, text: help, tiles })),
      ...data.tables.map(({ title, help, table }: any) => ({ title, text: help, table })),
    ],
  },
  '/sql': {
    title: 'SQL',
    icon: 'database',
    lead: 'Ask the database your own question. It can only read.',
    blocks: sql,
  },
  '/config': {
    title: 'Config',
    icon: 'settings',
    lead: 'The settings in use, and a check of the model.',
    blocks: config,
  },
  '/inspector/open': {
    title: 'MCP Inspector',
    icon: 'wrench',
    lead: 'A page to try the tools of the MCP server by hand.',
    poll: ({ state }) => state === 'starting' || state === 'stopping',
    blocks: inspector,
  },
};

const RUN: Page = {
  title: 'Run',
  icon: 'document',
  lead: 'One reading of one file.',
  poll: ({ jobs = [] }) => jobs.length > 0,
  blocks: run,
};

export const pageOf = (path: string) => {
  if (path.startsWith('/run/')) return { ...RUN, api: `/api${path}`, nav: '/runs' };
  const nav = path === '/inspector' ? '/inspector/open' : path;
  const api = { '/': '/api/overview', '/inspector/open': '/api/inspector' }[nav] ?? `/api${path}`;
  return PAGES[nav] && { ...PAGES[nav], api, nav };
};
