<script lang="ts">
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import List from '@odere-pro/ui-components-kit-svelte/List.svelte';

  type Props = { title: string; links: { label: string; href: string }[] };
  const { title, links }: Props = $props();
  const usable = $derived(links.filter(({ href }) => href !== ''));
</script>

{#if usable.length > 0}
  <div>
    <h3>{title}</h3>
    <List>
      {#snippet itemsContent()}
        {#each usable as { label, href }}
          <li><Link {href} label={label || href} /></li>
        {/each}
      {/snippet}
    </List>
  </div>
{/if}

<style>
  h3 {
    margin-block: 0 var(--ui-space-4);
  }
</style>
