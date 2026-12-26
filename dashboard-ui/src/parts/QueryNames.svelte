<script lang="ts">
  import List from '@odere-pro/ui-components-kit-svelte/List.svelte';

  const { title, names }: { title: string; names: string[] } = $props();
</script>

{#if names.length > 0}
  <div>
    <h3>{title}</h3>
    <List>
      {#snippet itemsContent()}
        {#each names as name}<li><code>{name}</code></li>{/each}
      {/snippet}
    </List>
  </div>
{/if}

<style>
  h3 {
    margin-block: 0 var(--ui-space-4);
  }

  code {
    overflow-wrap: anywhere;
  }
</style>
