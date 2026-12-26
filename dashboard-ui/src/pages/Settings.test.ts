import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { ConfigData, InspectorData } from '../types.ts';
import Config from './Config.svelte';
import Inspector from './Inspector.svelte';

const config: ConfigData = {
  csrf: 'c5rf',
  available: true,
  source: 'defaults',
  change: 'Change them in the config file.',
  can_check: true,
  said: { ok: true, at: '10:00:00 UTC', text: 'all is <well>' },
  groups: [
    { name: 'Model', help: 'Which model.', table: { columns: [{ name: 'setting', help: 'Name.' }], rows: [['num_ctx']] } },
  ],
};
const inspector: InspectorData = {
  csrf: 'c5rf',
  state: 'off',
  text: 'It is off.',
  url: null,
  action: 'on',
  said: null,
};
const configPage = (change: Partial<ConfigData>) => render(Config, { props: { data: { ...config, ...change } } }).body;
const inspectorPage = (change: Partial<InspectorData>) =>
  render(Inspector, { props: { data: { ...inspector, ...change } } }).body;

describe('Config', () => {
  it('shows the settings, the check and its result as text', () => {
    const body = configPage({});
    expect(body).toContain('num_ctx');
    expect(body).toContain('action="/config/check"');
    expect(body).toContain('value="c5rf"');
    expect(body).toContain('all is &lt;well>');
  });

  it('has no check without a model, and no settings without a config', () => {
    expect(configPage({ can_check: false })).not.toContain('/config/check');
    expect(configPage({ available: false })).toContain('started without a config');
  });
});

describe('Inspector', () => {
  it('turns on when it is off, and has no link', () => {
    const body = inspectorPage({});
    expect(body).toContain('action="/inspector/on"');
    expect(body).not.toContain('Open the MCP Inspector');
  });

  it('opens safely in a new tab when it is on', () => {
    const body = inspectorPage({ state: 'on', url: 'http://127.0.0.1:6274/', action: 'off' });
    expect(body).toContain('href="http://127.0.0.1:6274/"');
    expect(body).toContain('noreferrer noopener');
    expect(body).toContain('action="/inspector/off"');
  });

  it('shows a failed click', () => {
    expect(inspectorPage({ said: { ok: false, at: '10:00', text: 'OSError' } })).toContain('OSError');
  });
});
