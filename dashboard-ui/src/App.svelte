<script lang="ts">
  import '@odere-pro/ui-components-kit-css/theme.css';
  import AppNav from '@odere-pro/ui-components-kit-svelte/AppNav.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Frame from '@odere-pro/ui-components-kit-svelte/Frame.svelte';
  import ModeSwitch from '@odere-pro/ui-components-kit-svelte/ModeSwitch.svelte';
  import PageTitle from '@odere-pro/ui-components-kit-svelte/PageTitle.svelte';
  import { load } from './data.ts';
  import { NAV, REFRESH_MS, routeOf } from './routes.ts';

  const route = routeOf(location.pathname);
  const View = route?.view;
  const items = NAV.map((item) => ({
    ...item,
    current: item.href === route?.nav || (item.href === '/inspector/open' && route?.nav === '/inspector'),
  }));
  let data = $state.raw<unknown>(undefined);
  let error = $state('');

  const refresh = async () => {
    if (!route) return;
    const found = await load(route.api + location.search);
    if ('data' in found) {
      data = found.data;
      error = '';
    } else error = found.error;
    if (route.poll?.(data ?? {}) ?? false) setTimeout(refresh, REFRESH_MS);
  };
  void refresh();
</script>

<svelte:head><title>{route?.title ?? 'Not found'} · ocr-reader</title></svelte:head>

<Frame leftLabel="Pages" skipLabel="Skip to the content">
  {#snippet left()}
    <AppNav label="Pages" appName="ocr-reader" menuLabel="List of pages" {items} />
  {/snippet}
  {#snippet header()}
    <PageTitle title={route?.title ?? 'Not found'} lead={route?.lead ?? 'There is no page at this address.'} />
  {/snippet}
  <div class="page">
    <div class="mode">
      <ModeSwitch dark="Dark" light="Light" toDark="Switch to dark mode" toLight="Switch to light mode" />
    </div>
    {#if error}<ErrorNote errorLabel="Error" message={error} />{/if}
    {#if View && data !== undefined}<View {data} />{/if}
  </div>
</Frame>

<style>
  .page {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-7);
  }

  .page :global(.ui-section + .ui-section) {
    margin-block-start: var(--ui-space-7);
  }

  .page > :global(.ui-section + .ui-section) {
    margin-block-start: 0;
  }

  .mode {
    justify-self: end;
  }
</style>
