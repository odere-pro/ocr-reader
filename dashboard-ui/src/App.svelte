<script lang="ts">
  import '@odere-pro/ui-components-kit-css/theme.css';
  import AppNav from '@odere-pro/ui-components-kit-svelte/AppNav.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Frame from '@odere-pro/ui-components-kit-svelte/Frame.svelte';
  import ModeSwitch from '@odere-pro/ui-components-kit-svelte/ModeSwitch.svelte';
  import PageTitle from '@odere-pro/ui-components-kit-svelte/PageTitle.svelte';
  import './app.css';
  import BlockView from './BlockView.svelte';
  import { PAGES, pageOf } from './pages.ts';
  import type { Block } from './types.ts';

  const REFRESH_MS = 2000;
  const MESSAGES: Record<number, string> = {
    404: 'There is no such run. Open Runs to see each run.',
    503: 'The run database cannot be read. Run a job first.',
  };
  const page = pageOf(location.pathname);
  const links = Object.entries(PAGES).map(([href, { title, icon }]) => ({ label: title, href, icon }));
  links.splice(-1, 0, { label: 'API page', href: '/swagger', icon: 'code' });
  const items = links.map((link) => ({ ...link, current: link.href === page?.nav }));
  let data = $state.raw<any>();
  let error = $state('');
  const blocks = $derived(data && page ? page.blocks(data).filter((block): block is Block => Boolean(block)) : []);

  const refresh = async () => {
    if (!page) return;
    try {
      const reply = await fetch(page.api + location.search);
      if (reply.ok) data = await reply.json();
      error = reply.ok ? '' : (MESSAGES[reply.status] ?? `The server answered ${reply.status}.`);
    } catch {
      error = 'The dashboard server does not answer. Start it again, then load this page.';
    }
    if (page.poll?.(data ?? {})) setTimeout(refresh, REFRESH_MS);
  };
  void refresh();
</script>

<svelte:head><title>{page?.title ?? 'Not found'} · ocr-reader</title></svelte:head>

<Frame leftLabel="Pages" skipLabel="Skip to the content">
  {#snippet left()}
    <AppNav label="Pages" appName="ocr-reader" menuLabel="List of pages" {items} />
  {/snippet}
  {#snippet header()}
    <PageTitle title={page?.title ?? 'Not found'} lead={page?.lead ?? 'There is no page at this address.'} />
  {/snippet}
  <div class="page">
    <div class="mode">
      <ModeSwitch dark="Dark" light="Light" toDark="Switch to dark mode" toLight="Switch to light mode" />
    </div>
    {#if error}<ErrorNote errorLabel="Error" message={error} />{/if}
    {#each blocks as block, index (block.title ?? index)}<BlockView {block} />{/each}
  </div>
</Frame>

<style>
  .mode {
    justify-self: end;
  }
</style>
