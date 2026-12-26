<script lang="ts">
  import Badge from '@odere-pro/ui-components-kit-svelte/Badge.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Popover from '@odere-pro/ui-components-kit-svelte/Popover.svelte';
  import Table from '@odere-pro/ui-components-kit-svelte/Table.svelte';
  import type { LogEvent } from '../types.ts';
  import { runHref, toneOf } from './cells.ts';
  import Details from './Details.svelte';

  const { events }: { events: LogEvent[] } = $props();
  const head = ['Time', 'Level', 'Event', 'Run', 'Summary'];
</script>

{#if events.length === 0}
  <p class="muted">No events.</p>
{:else}
  <Table caption="Events" captionHidden compact {head} rows={[]}>
    {#snippet rowsContent()}
      <thead>
        <tr>{#each head as name}<th scope="col">{name}</th>{/each}</tr>
      </thead>
      <tbody>
        {#each events as { id, ts, level, event, run_id, job_id, summary, fields } (id)}
          <tr>
            <td>{ts}</td>
            <td><Badge label={level} tone={toneOf(level)} /></td>
            <th scope="row">
              <Popover label={event}>
                {#if job_id}<p>Job: {job_id}</p>{/if}
                <Details text={fields} />
              </Popover>
            </th>
            <td>{#if run_id}<Link href={runHref(run_id)} label={run_id} />{:else}–{/if}</td>
            <td class="muted">{summary}</td>
          </tr>
        {/each}
      </tbody>
    {/snippet}
  </Table>
{/if}

<style>
  td.muted {
    min-inline-size: 14rem;
    white-space: normal;
    overflow-wrap: anywhere;
  }
</style>
