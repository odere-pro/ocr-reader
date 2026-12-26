<script lang="ts">
  import Badge from '@odere-pro/ui-components-kit-svelte/Badge.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Popover from '@odere-pro/ui-components-kit-svelte/Popover.svelte';
  import Table from '@odere-pro/ui-components-kit-svelte/Table.svelte';
  import type { LogEvent } from '../types.ts';
  import { runHref, toneOf } from './cells.ts';

  const { events }: { events: LogEvent[] } = $props();
  const head = ['Time', 'Level', 'Event', 'Run', 'Summary'];
  const scrollBox = { role: 'region', 'aria-label': 'Fields of the event', tabindex: 0 };
  const has = (text: string | null): text is string => text !== null && text.trim() !== '';
</script>

{#snippet level(word: string)}
  {#if has(word)}<Badge label={word} tone={toneOf(word)} />{:else}–{/if}
{/snippet}

{#snippet run(id: string | null)}
  {#if has(id)}<Link href={runHref(id)} label={id} />{:else}–{/if}
{/snippet}

{#if events.length === 0}
  <p>No events.</p>
{:else}
  <Table caption="Events" captionHidden compact {head} rows={[]}>
    {#snippet rowsContent()}
      <thead>
        <tr>{#each head as name}<th scope="col">{name}</th>{/each}</tr>
      </thead>
      <tbody>
        {#each events as event (event.id)}
          <tr>
            <td class="time">{event.ts}</td>
            <td>{@render level(event.level)}</td>
            <th scope="row">
              <Popover label={has(event.event) ? event.event : 'No name'}>
                <dl>
                  <dt>Level</dt>
                  <dd>{@render level(event.level)}</dd>
                  <dt>Time</dt>
                  <dd>{event.ts}</dd>
                  <dt>Run</dt>
                  <dd>{@render run(event.run_id)}</dd>
                  <dt>Job</dt>
                  <dd>{has(event.job_id) ? event.job_id : '–'}</dd>
                </dl>
                {#if has(event.fields)}<pre {...scrollBox}>{event.fields}</pre>{/if}
              </Popover>
            </th>
            <td class="run">{@render run(event.run_id)}</td>
            <td class="summary">{event.summary}</td>
          </tr>
        {/each}
      </tbody>
    {/snippet}
  </Table>
{/if}

<style>
  p {
    margin: 0;
    color: var(--ui-color-muted);
  }

  .time,
  .run {
    white-space: nowrap;
  }

  .summary {
    min-inline-size: calc(var(--ui-space-9) + var(--ui-space-8));
    color: var(--ui-color-muted);
    overflow-wrap: anywhere;
  }

  dl {
    display: grid;
    grid-template-columns: max-content minmax(0, 1fr);
    gap: var(--ui-space-2) var(--ui-space-4);
    font-weight: var(--ui-type-body-weight);
  }

  dt {
    color: var(--ui-color-muted);
  }

  dd {
    margin: 0;
  }

  pre {
    max-block-size: 30vh;
    overflow: auto;
    font-family: var(--ui-font-mono);
    font-size: var(--ui-type-code-size);
    font-weight: var(--ui-type-code-weight);
    line-height: var(--ui-type-small-line-height);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  pre:focus-visible {
    outline: var(--ui-focus-width) solid var(--ui-color-focus);
    outline-offset: var(--ui-focus-offset);
  }
</style>
