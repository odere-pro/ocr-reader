<script lang="ts">
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import PostButton from '../parts/PostButton.svelte';
  import SaidNote from '../parts/SaidNote.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { ConfigData } from '../types.ts';

  const { data }: { data: ConfigData } = $props();
</script>

{#if !data.available}
  <p>This dashboard was started without a config.</p>
{:else}
  <p>
    Source: {data.source}. These are the settings as read by the dashboard at its start. Each server reads its own once.
    {data.change}
  </p>
  <Section id="connection" title="Connection">
    <div class="block">
      {#if data.can_check}
        {#if data.said}<SaidNote said={data.said} />{/if}
        <PostButton action="/config/check" label="Check the connection" csrf={data.csrf} seal />
      {:else}
        <p>There is no model here (provider none). Scans and photos are not read.</p>
      {/if}
    </div>
  </Section>
  <Section id="inspector" title="MCP Inspector">
    <p><Link href="/inspector" label="Turn the MCP Inspector on or off" /></p>
  </Section>
  {#each data.groups as { name, help, table } (name)}
    <Section id={`config-${name.toLowerCase()}`} title={name}>
      <div class="block">
        <p>{help}</p>
        <TableView {table} caption={`${name} settings`} />
      </div>
    </Section>
  {/each}
{/if}

<style>
  .block {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }

  p {
    margin: 0;
  }
</style>
