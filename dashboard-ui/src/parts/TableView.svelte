<script lang="ts">
  import Badge from '@odere-pro/ui-components-kit-svelte/Badge.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Table from '@odere-pro/ui-components-kit-svelte/Table.svelte';
  import type { TableData } from '../types.ts';
  import { isWord, numericColumns, runHref, showCell, toneOf } from './cells.ts';
  import Columns from './Columns.svelte';

  type Props = { table: TableData; caption: string; empty?: string };
  const { table, caption, empty = 'No data yet.' }: Props = $props();
  const numeric = $derived(numericColumns(table));
  const WHOLE = ['run_id', 'ts', 'created', 'seen', 'last_seen', 'day', 'status'];
  const nameOf = (column: number) => table.columns[column]?.name ?? '';
  const kind = (column: number) => (numeric.has(column) ? 'number' : undefined);
</script>

{#if table.rows.length === 0}
  <p>{empty}</p>
{:else}
  <div class="table">
    <Columns columns={table.columns} of={caption} />
    <Table {caption} captionHidden compact head={table.columns.map(({ name }) => name)} rows={[]}>
      {#snippet rowsContent()}
        <thead>
          <tr>
            {#each table.columns as { name }, column}
              <th scope="col" data-num={kind(column) && ''}>{name}</th>
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each table.rows as row}
            <tr>
              {#each row as cell, column}
                <td data-num={kind(column) && ''} class={{ whole: WHOLE.includes(nameOf(column)) }}>
                  {#if nameOf(column) === 'run_id' && typeof cell === 'string' && cell !== ''}
                    <Link href={runHref(cell)} label={cell} />
                  {:else if isWord(nameOf(column), cell)}
                    <Badge label={cell} tone={toneOf(cell)} />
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
  </div>
{/if}

<style>
  .whole {
    white-space: nowrap;
  }

  .table {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-3);
  }

  p {
    margin: 0;
    color: var(--ui-color-muted);
  }
</style>
