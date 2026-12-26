<script lang="ts">
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import List from '@odere-pro/ui-components-kit-svelte/List.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import TextArea from '@odere-pro/ui-components-kit-svelte/TextArea.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { SqlData } from '../types.ts';

  const { data }: { data: SqlData } = $props();
  let form: HTMLFormElement;
  const questions = $derived([...data.insights, { group: 'Examples', questions: data.examples }]);
  const names = $derived([
    { title: 'Tables', items: data.tables },
    { title: 'Views', items: data.views },
  ]);
</script>

<form method="get" action="/sql" bind:this={form}>
  <TextArea
    label="Query"
    name="q"
    value={data.query}
    rows={8}
    help="One SQL query for SQLite. Queries are read-only: they cannot change the data."
    spellcheck={false}
  />
  <Button label="Run the query" seal onclick={() => form.requestSubmit()} />
</form>
{#if data.error !== null}
  <ErrorNote
    errorLabel="Error"
    message={data.error || 'The query failed.'}
    detail="Change the query, then run it again."
  />
{:else if data.table}
  <Section id="result" title="Result">
    <p>{data.note}</p>
    <TableView table={data.table} caption="Query result" empty="The query gave no rows." />
  </Section>
{/if}
<Section id="questions" title="Ready questions">
  <div class="columns">
    {#each questions as { group, questions: links } (group)}
      <Section id={`questions-${group.toLowerCase()}`} title={group} level={3}>
        <List>
          {#snippet itemsContent()}
            {#each links as { label, href } (label)}<li><Link {href} {label} /></li>{/each}
          {/snippet}
        </List>
      </Section>
    {/each}
  </div>
</Section>
<Section id="names" title="Tables and views">
  <div class="columns">
    {#each names as { title, items } (title)}
      <Section id={`names-${title.toLowerCase()}`} {title} level={3}>
        <List items={items.map((text) => ({ text }))} />
      </Section>
    {/each}
  </div>
</Section>

<style>
  form {
    display: grid;
    justify-items: start;
    gap: var(--ui-space-5);
  }

  form > :global(:first-child) {
    inline-size: 100%;
  }

  form :global(textarea) {
    font-family: var(--ui-font-mono);
  }
</style>
