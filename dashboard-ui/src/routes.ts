import type { Component } from 'svelte';
import Config from './pages/Config.svelte';
import Inspector from './pages/Inspector.svelte';
import Logs from './pages/Logs.svelte';
import Metrics from './pages/Metrics.svelte';
import Overview from './pages/Overview.svelte';
import Progress from './pages/Progress.svelte';
import Run from './pages/Run.svelte';
import Runs from './pages/Runs.svelte';
import Sql from './pages/Sql.svelte';
import type { InspectorData, RunData } from './types.ts';

export const REFRESH_MS = 2000;
const MOVING = ['starting', 'stopping'];

export type Route = {
  title: string;
  lead: string;
  api: string;
  nav: string;
  view: Component<{ data: any }>;
  poll?: (data: any) => boolean;
};

const page = (title: string, path: string, view: Route['view'], lead: string): Route => ({
  title,
  lead,
  api: `/api${path === '/' ? '/overview' : path}`,
  nav: path,
  view,
});

const inspector: Route = {
  ...page('MCP Inspector', '/inspector', Inspector, 'A page to try the tools of the MCP server by hand.'),
  poll: (data: InspectorData) => MOVING.includes(data.state),
};

const ROUTES: Record<string, Route> = {
  '/': page('Overview', '/', Overview, 'How many files were read well, how fast, and what needs a look.'),
  '/progress': {
    ...page('Progress', '/progress', Progress, 'Files being read right now. The page refreshes by itself.'),
    poll: () => true,
  },
  '/runs': page('Runs', '/runs', Runs, 'One line for each file that was read.'),
  '/logs': page('Logs', '/logs', Logs, 'Every event the app wrote, newest first.'),
  '/metrics': page('Metrics', '/metrics', Metrics, 'All the numbers behind the overview.'),
  '/sql': page('SQL', '/sql', Sql, 'Ask the database your own question. It can only read.'),
  '/config': page('Config', '/config', Config, 'The settings in use, and a check of the model.'),
  '/inspector': inspector,
  '/inspector/open': inspector,
};

export const routeOf = (path: string): Route | undefined => {
  if (!path.startsWith('/run/')) return ROUTES[path];
  return {
    title: 'Run',
    lead: 'One reading of one file.',
    api: `/api${path}`,
    nav: '/runs',
    view: Run,
    poll: (data: Partial<RunData>) => (data.jobs?.length ?? 0) > 0,
  };
};

export const NAV = [
  { label: 'Overview', href: '/', icon: 'home' },
  { label: 'Progress', href: '/progress', icon: 'clock' },
  { label: 'Runs', href: '/runs', icon: 'document' },
  { label: 'Logs', href: '/logs', icon: 'text_bullet_list_ltr' },
  { label: 'Metrics', href: '/metrics', icon: 'data_bar_vertical' },
  { label: 'SQL', href: '/sql', icon: 'database' },
  { label: 'Config', href: '/config', icon: 'settings' },
  { label: 'API page', href: '/swagger', icon: 'code' },
  { label: 'MCP Inspector', href: '/inspector/open', icon: 'wrench' },
];
