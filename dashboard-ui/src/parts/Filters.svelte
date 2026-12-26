<script lang="ts">
  import Autocomplete from '@odere-pro/ui-components-kit-svelte/Autocomplete.svelte';
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';
  import Field from '@odere-pro/ui-components-kit-svelte/Field.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Select from '@odere-pro/ui-components-kit-svelte/Select.svelte';
  import type { FilterField } from '../types.ts';

  const { action, filters }: { action: string; filters: FilterField[] } = $props();
  let form: HTMLFormElement;
  const optionsOf = (any: boolean, choices: string[]) => [
    ...(any ? [{ value: '', label: 'All' }] : []),
    ...choices.map((choice) => ({ value: choice, label: choice })),
  ];
</script>

<form method="get" {action} bind:this={form} class="columns">
  {#each filters as { name, label, value, help, kind, choices, any } (name)}
    {#if kind === 'choice'}
      <Select {label} {name} {value} {help} options={optionsOf(any, choices)} />
    {:else if kind === 'suggest'}
      <Autocomplete
        {label}
        {name}
        {value}
        {help}
        options={choices}
        emptyLabel="No name in the list matches. You can still use this text."
        countLabel={'Names in the list: {count}'}
      />
    {:else if kind === 'time'}
      <Field {label} {name} {value} {help} type="datetime-local" step="1" />
    {:else}
      <Field {label} {name} {value} {help} />
    {/if}
  {/each}
  <div class="row">
    <input type="submit" value="Filter" hidden />
    <Button label="Filter" seal onclick={() => form.requestSubmit()} />
    <Link href={action} label="Clear" />
  </div>
</form>

<style>
  .row {
    grid-column: 1 / -1;
  }
</style>
