<script lang="ts">
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import type { LinkTo } from '../types.ts';

  const { pager, note }: { pager: LinkTo[]; note: string } = $props();
</script>

{#if pager.length > 0 || note !== ''}
  <nav aria-label="Pages of the list">
    {#each pager as { label, href } (label)}
      {#if href}<Link {href} {label} />{:else}<span>{label}</span>{/if}
    {/each}
    {#if note !== ''}<span>{note}</span>{/if}
  </nav>
{/if}

<style>
  nav {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ui-space-3) var(--ui-space-5);
  }

  span {
    color: var(--ui-color-muted);
  }
</style>
