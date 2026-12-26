<script lang="ts">
  import Badge from '@odere-pro/ui-components-kit-svelte/Badge.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Popover from '@odere-pro/ui-components-kit-svelte/Popover.svelte';
  import ProgressBar from '@odere-pro/ui-components-kit-svelte/ProgressBar.svelte';
  import Table from '@odere-pro/ui-components-kit-svelte/Table.svelte';
  import { isNumeric, shown, toneOf } from './cells.ts';
  import PostButton from './PostButton.svelte';
  import type { TableData } from './types.ts';

  const { table, caption }: { table: TableData; caption: string } = $props();
  const names = $derived(table.columns.map(({ name }) => name));
  const help = $derived([...new Map(table.columns.filter(({ help }) => help).map(({ name, help }) => [name, help]))]);
  const rows = $derived(table.rows.map((row) => row.map((cell, column) => shown(names[column] ?? '', cell))));
  const nums = $derived(names.map((_, column) => (isNumeric(table, column) ? '' : undefined)));
  const scrollBox = { role: 'region', 'aria-label': 'Full text', tabindex: 0 };
</script>

{#if help.length > 0}
  <Popover label={`Columns of ${caption}`}>
    <Table caption={`Columns of ${caption}`} captionHidden compact head={['Column', 'Meaning']} rows={help} />
  </Popover>
{/if}
<Table {caption} captionHidden compact head={names} rows={[]}>
  {#snippet rowsContent()}
    <thead>
      <tr>{#each names as name, column}<th scope="col" data-num={nums[column]}>{name}</th>{/each}</tr>
    </thead>
    <tbody>
      {#each rows as row, index (table.keys?.[index] ?? index)}
        <tr>
          {#each row as cell, column}
            <td data-num={nums[column]}>
              {#if typeof cell === 'string'}{cell}
              {:else if 'href' in cell}<Link {...cell} />
              {:else if 'badge' in cell}<Badge label={cell.badge} tone={toneOf(cell.badge)} />
              {:else if 'open' in cell}<Popover label={cell.open}><pre {...scrollBox}>{cell.text}</pre></Popover>
              {:else if 'done' in cell}
                <div class="progress">
                  <ProgressBar label="Pages" value={cell.done} max={cell.of} text={`${cell.done} of ${cell.of} pages`} />
                </div>
              {:else if 'note' in cell}<div class="note muted">{cell.note}</div>
              {:else}<PostButton {...cell} />{/if}
            </td>
          {/each}
        </tr>
      {/each}
    </tbody>
  {/snippet}
</Table>
