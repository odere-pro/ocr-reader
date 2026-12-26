<script lang="ts">
  import Badge from '@odere-pro/ui-components-kit-svelte/Badge.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import ProgressBar from '@odere-pro/ui-components-kit-svelte/ProgressBar.svelte';
  import Table from '@odere-pro/ui-components-kit-svelte/Table.svelte';
  import type { Job } from '../types.ts';
  import { runHref, toneOf } from './cells.ts';
  import PostButton from './PostButton.svelte';

  const { jobs, csrf }: { jobs: Job[]; csrf: string } = $props();
  const head = ['File', 'Step', 'Progress', 'Now', 'Elapsed', 'Last event', 'State', 'Action'];
  const pages = (job: Job) => `${job.pages_done ?? 0} of ${job.pages_total ?? 1} pages`;
</script>

{#if jobs.length === 0}
  <p>No file is being read.</p>
{:else}
  <Table caption="Files being read" captionHidden {head} rows={[]}>
    {#snippet rowsContent()}
      <thead>
        <tr>{#each head as name}<th scope="col">{name}</th>{/each}</tr>
      </thead>
      <tbody>
        {#each jobs as job (job.run_id)}
          <tr>
            <th scope="row"><Link href={runHref(job.run_id)} label={job.filename || job.run_id} /></th>
            <td>{job.stage}</td>
            <td class="progress">
              {#if job.fraction === null}–{:else}
                <ProgressBar label="Pages" value={job.pages_done ?? 0} max={job.pages_total ?? 1} text={pages(job)} />
              {/if}
            </td>
            <td>{job.now || '–'}</td>
            <td>{job.elapsed}</td>
            <td>{job.quiet}</td>
            <td><Badge label={job.state} tone={toneOf(job.state)} /></td>
            <td>
              {#if job.state !== 'cancelling'}
                <PostButton action="/progress/cancel" label="Cancel" {csrf} fields={{ run_id: job.run_id }} />
              {/if}
            </td>
          </tr>
        {/each}
      </tbody>
    {/snippet}
  </Table>
{/if}

<style>
  .progress {
    min-inline-size: 11rem;
  }

  p {
    margin: 0;
    color: var(--ui-color-muted);
  }
</style>
