<script lang="ts">
  import Autocomplete from '@odere-pro/ui-components-kit-svelte/Autocomplete.svelte';
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';
  import Field from '@odere-pro/ui-components-kit-svelte/Field.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Popover from '@odere-pro/ui-components-kit-svelte/Popover.svelte';
  import Select from '@odere-pro/ui-components-kit-svelte/Select.svelte';
  import type { FilterField } from '../types.ts';

  const { action, filters }: { action: string; filters: FilterField[] } = $props();
  const fields = $derived(filters.map((filter) => ({ ...filter, label: filter.label || filter.name })));
  const helped = $derived(fields.filter(({ help }) => help !== ''));
  const TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,3})?)?$/;
  let form: HTMLFormElement;

  const isTime = (value: string) => value === '' || (TIME.test(value) && !Number.isNaN(Date.parse(value)));
  const known = (texts: string[]) => [...new Set(texts)].filter((text) => text.trim() !== '');
  const optionsOf = (any: boolean, choices: string[], value: string) => {
    const options = known([...choices, value]).map((choice) => ({ value: choice, label: choice }));
    return any || options.length === 0 ? [{ value: '', label: 'All' }, ...options] : options;
  };
</script>

<form method="get" {action} bind:this={form}>
  <div class="fields">
    {#each fields as { name, label, value, kind, choices, any } (name)}
      {#if kind === 'choice'}
        <Select {label} {name} {value} options={optionsOf(any, choices, value)} />
      {:else if kind === 'suggest'}
        <Autocomplete
          {label}
          {name}
          {value}
          options={known(choices)}
          emptyLabel="No name in the list matches. You can still use this text."
          countLabel={'Names in the list: {count}'}
        />
      {:else if kind === 'time' && isTime(value)}
        <Field {label} {name} {value} type="datetime-local" step="1" />
      {:else}
        <Field {label} {name} {value} />
      {/if}
    {/each}
  </div>
  <div class="actions">
    <input type="submit" value="Filter" hidden />
    <Button label="Filter" seal onclick={() => form.requestSubmit()} />
    <Link href={action} label="Clear" />
    {#if helped.length > 0}
      <Popover label="How the filters work">
        <dl>
          {#each helped as { name, label, help } (name)}
            <dt>{label}</dt>
            <dd>{help}</dd>
          {/each}
        </dl>
      </Popover>
    {/if}
  </div>
</form>

<style>
  form {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }

  .fields {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, calc(var(--ui-space-9) + var(--ui-space-8))), 1fr));
    gap: var(--ui-space-5);
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ui-space-4);
  }

  dl,
  dd {
    margin: 0;
  }

  dd {
    margin-block-end: var(--ui-space-3);
    color: var(--ui-color-muted);
  }
</style>
