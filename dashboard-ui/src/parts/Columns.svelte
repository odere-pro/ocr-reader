<script lang="ts">
  import Popover from '@odere-pro/ui-components-kit-svelte/Popover.svelte';
  import type { Column } from '../types.ts';

  const { columns, of }: { columns: Column[]; of: string } = $props();
  const helped = $derived(columns.filter(({ help }) => help !== ''));
</script>

{#if helped.length > 0}
  <Popover label={`Columns of ${of}`}>
    <dl>
      {#each helped as { name, help } (name)}
        <dt>{name}</dt>
        <dd>{help}</dd>
      {/each}
    </dl>
  </Popover>
{/if}

<style>
  dl,
  dd {
    margin: 0;
  }

  dt {
    font-family: var(--ui-font-mono);
  }

  dd {
    margin-block-end: var(--ui-space-3);
    color: var(--ui-color-muted);
  }
</style>
