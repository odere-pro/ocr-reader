<script lang="ts">
  import Badge from '@odere-pro/ui-components-kit-svelte/Badge.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Popover from '@odere-pro/ui-components-kit-svelte/Popover.svelte';
  import Table from '@odere-pro/ui-components-kit-svelte/Table.svelte';
  import type { TableData } from '../types.ts';
  import { isWord, numericColumns, runHref, showCell, toneOf } from './cells.ts';
  import Details from './Details.svelte';

  type Props = { table: TableData; caption: string; empty?: string };
  const { table, caption, empty = 'No data yet.' }: Props = $props();
  const SHORT = 80;
  const names = $derived(table.columns.map(({ name }) => name));
  const help = $derived([...new Map(table.columns.filter((column) => column.help).map(({ name, help }) => [name, help]))]);
  const numeric = $derived(numericColumns(table));
  const num = (column: number) => (numeric.has(column) ? '' : undefined);
</script>

{#if table.rows.length === 0}
  <p class="muted">{empty}</p>
{:else}
  {#if help.length > 0}
    <Popover label={`Columns of ${caption}`}>
      <Table caption={`Columns of ${caption}`} captionHidden compact head={['Column', 'Meaning']} rows={help} />
    </Popover>
  {/if}
  <Table {caption} captionHidden compact head={names} rows={[]}>
    {#snippet rowsContent()}
      <thead>
        <tr>{#each names as name, column}<th scope="col" data-num={num(column)}>{name}</th>{/each}</tr>
      </thead>
      <tbody>
        {#each table.rows as row}
          <tr>
            {#each row as cell, column}
              <td data-num={num(column)}>
                {#if names[column] === 'run_id' && cell}
                  <Link href={runHref(String(cell))} label={String(cell)} />
                {:else if isWord(names[column] ?? '', cell)}
                  <Badge label={cell} tone={toneOf(cell)} />
                {:else if String(cell).length > SHORT}
                  <Popover label={`${String(cell).slice(0, SHORT / 2)}…`}><Details text={String(cell)} /></Popover>
                {:else}
                  {showCell(cell)}
                {/if}
              </td>
            {/each}
          </tr>
        {/each}
      </tbody>
    {/snippet}
  </Table>
{/if}
