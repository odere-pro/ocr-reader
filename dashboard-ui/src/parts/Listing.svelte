<script lang="ts">
  import type { Snippet } from 'svelte';
  import Callout from '@odere-pro/ui-components-kit-svelte/Callout.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import type { Listing } from '../types.ts';
  import Filters from './Filters.svelte';

  type Props = { data: Listing; action: string; filled: boolean; children: Snippet };
  const { data, action, filled, children }: Props = $props();
</script>

{#snippet pager()}
  {#if data.pager.length > 0}
    <nav aria-label="Pages of the list" class="row muted">
      {#each data.pager as { label, href } (label)}
        {#if href}<Link {href} {label} />{:else}<span>{label}</span>{/if}
      {/each}
      <span>{data.note}</span>
    </nav>
  {/if}
{/snippet}

{#each data.ignored as line}<Callout label={`Ignored: ${line}`} icon="warning" />{/each}
<Filters {action} filters={data.filters} />
{@render pager()}
{#if data.slow}
  <ErrorNote errorLabel="Error" message="This search took too long. Choose a shorter time or fewer words." />
{:else}
  {@render children()}
  {#if filled}{@render pager()}{/if}
{/if}
