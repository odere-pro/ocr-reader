<script lang="ts">
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import QueryForm from '../parts/QueryForm.svelte';
  import QueryLinks from '../parts/QueryLinks.svelte';
  import QueryNames from '../parts/QueryNames.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { SqlData } from '../types.ts';

  const { data }: { data: SqlData } = $props();
  const result = $derived(
    data.table && {
      ...data.table,
      columns: data.table.columns.map((column, at, all) =>
        all.findIndex(({ name }) => name === column.name) === at ? column : { ...column, help: '' },
      ),
    },
  );
</script>

<div class="block">
  <QueryForm query={data.query} />
  {#if data.error !== null}
    <ErrorNote
      errorLabel="Error."
      message={data.error || 'The query failed.'}
      detail="Change the query, then run it again."
    />
  {:else}
    {#if data.note}<p>{data.note}</p>{/if}
    {#if result}<TableView table={result} caption="Query result" empty="The query gave no rows." />{/if}
  {/if}
</div>
<Section id="questions" title="Ready questions">
  <div class="lists">
    {#each data.insights as { group, questions }}
      <QueryLinks title={group || 'Other'} links={questions} />
    {/each}
    <QueryLinks title="Examples" links={data.examples} />
  </div>
</Section>
<Section id="names" title="Tables and views">
  <div class="lists">
    <QueryNames title="Tables" names={data.tables} />
    <QueryNames title="Views" names={data.views} />
  </div>
</Section>

<style>
  .block {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }

  .lists {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
    gap: var(--ui-space-6);
  }

  p {
    margin: 0;
  }
</style>
