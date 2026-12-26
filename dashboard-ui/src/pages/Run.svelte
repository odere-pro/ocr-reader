<script lang="ts">
  import Callout from '@odere-pro/ui-components-kit-svelte/Callout.svelte';
  import CopyButton from '@odere-pro/ui-components-kit-svelte/CopyButton.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import Events from '../parts/Events.svelte';
  import Jobs from '../parts/Jobs.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { RunData } from '../types.ts';

  const { data }: { data: RunData } = $props();
</script>

<p class="id">Run id: <code>{data.run_id}</code></p>
{#if data.finished}
  <Section id="result" title="Result"><TableView table={data.facts} caption="Result" /></Section>
  <Section id="pages" title="Pages">
    <TableView table={data.pages} caption="Pages" empty="No pages were recorded." />
  </Section>
  <Section id="calls" title="Model calls">
    <TableView table={data.calls} caption="Model calls" empty="No model was called." />
  </Section>
{:else}
  <Callout label="Not finished: it is in progress, or it stopped." />
  {#if data.jobs.length > 0}<Jobs jobs={data.jobs} csrf={data.csrf} />{/if}
{/if}
<Section id="events" title="Log events">
  <div class="block">
    {#if data.logs}<p><Link href={data.logs} label="Show in Logs" /></p>{/if}
    <Events events={data.events} />
  </div>
</Section>
{#if data.finished}
  <Section id="metadata" title="Metadata">
    {#if data.metadata}
      <CopyButton label="Copy" done="Copied" error="Select the text" errorLabel="Error" description="the metadata">
        <pre><code>{data.metadata}</code></pre>
      </CopyButton>
    {:else}
      <p>No metadata was stored.</p>
    {/if}
  </Section>
{/if}

<style>
  .block {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }

  .id {
    overflow-wrap: anywhere;
  }

  p {
    margin: 0;
  }
</style>
