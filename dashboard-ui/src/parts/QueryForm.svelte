<script lang="ts">
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';
  import TextArea from '@odere-pro/ui-components-kit-svelte/TextArea.svelte';

  const { query }: { query: string } = $props();
  let form: HTMLFormElement;
</script>

<form method="get" action="/sql" bind:this={form}>
  <TextArea
    label="Query"
    name="q"
    value={query}
    rows={8}
    help="One SQL query for SQLite. Queries are read-only: they cannot change the data."
    spellcheck={false}
  />
  <div><Button label="Run the query" seal onclick={() => form.requestSubmit()} /></div>
</form>

<style>
  form {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }

  form :global(textarea) {
    font-family: var(--ui-font-mono);
  }
</style>
