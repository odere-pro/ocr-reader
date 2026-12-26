<script lang="ts">
  import Autocomplete from '@odere-pro/ui-components-kit-svelte/Autocomplete.svelte';
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';
  import Field from '@odere-pro/ui-components-kit-svelte/Field.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Select from '@odere-pro/ui-components-kit-svelte/Select.svelte';
  import TextArea from '@odere-pro/ui-components-kit-svelte/TextArea.svelte';
  import type { Block } from './types.ts';

  const { action, submit, clear = false, fields }: NonNullable<Block['form']> = $props();
  let form: HTMLFormElement;
  const optionsOf = (any: boolean, choices: string[]) => [
    ...(any ? [{ value: '', label: 'All' }] : []),
    ...choices.map((choice) => ({ value: choice, label: choice })),
  ];
</script>

<form method="get" {action} bind:this={form} class="columns">
  {#each fields as { name, label, value, help, kind, choices = [], any = false } (name)}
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
    {:else if kind === 'sql'}
      <TextArea {label} {name} {value} {help} rows={8} spellcheck={false} />
    {:else}
      <Field {label} {name} {value} {help} />
    {/if}
  {/each}
  <div class="row">
    <input type="submit" value={submit} hidden />
    <Button label={submit} seal onclick={() => form.requestSubmit()} />
    {#if clear}<Link href={action} label="Clear" />{/if}
  </div>
</form>

<style>
  .row,
  form > :global(:has(textarea)) {
    grid-column: 1 / -1;
  }

  form :global(textarea) {
    font-family: var(--ui-font-mono);
  }
</style>
