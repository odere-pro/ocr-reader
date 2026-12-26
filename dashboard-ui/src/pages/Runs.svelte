<script lang="ts">
  import Callout from '@odere-pro/ui-components-kit-svelte/Callout.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Filters from '../parts/Filters.svelte';
  import Pager from '../parts/Pager.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { RunsData } from '../types.ts';

  const { data }: { data: RunsData } = $props();
</script>

<div class="list">
  {#each data.ignored as line}
    <Callout label={`Ignored: ${line}`} icon="warning" />
  {/each}
  <Filters action="/runs" filters={data.filters} />
  <Pager pager={data.pager} note={data.note} />
  {#if data.slow}
    <ErrorNote
      errorLabel="Error."
      message="This search took too long. Choose a shorter time or fewer words."
    />
  {:else}
    <TableView table={data.table} caption="Runs" empty="No runs." />
    {#if data.table.rows.length > 0}<Pager pager={data.pager} note={data.note} />{/if}
  {/if}
</div>

<style>
  .list {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }
</style>
