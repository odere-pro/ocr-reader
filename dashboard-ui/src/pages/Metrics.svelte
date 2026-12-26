<script lang="ts">
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import StatTiles from '@odere-pro/ui-components-kit-svelte/StatTiles.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { MetricsData } from '../types.ts';

  const { data }: { data: MetricsData } = $props();
  const slug = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, '-');
</script>

<p><Link href="/metrics.json" label="The numbers as JSON, for scripts" /></p>
<div>
  {#each data.groups as { name, help, tiles } (name)}
    <Section id={`group-${slug(name)}`} title={name}>
      <div class="block">
        {#if help}<p>{help}</p>{/if}
        <div class="tiles"><StatTiles {tiles} /></div>
      </div>
    </Section>
  {/each}
  {#each data.tables as { title, help, table } (title)}
    <Section id={`table-${slug(title)}`} {title}>
      <div class="block">
        {#if help}<p>{help}</p>{/if}
        <TableView {table} caption={title} />
      </div>
    </Section>
  {/each}
</div>

<style>
  .block {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--ui-space-5);
  }

  .tiles > :global(dl) {
    grid-template-columns: repeat(
      auto-fill,
      minmax(min(calc(var(--ui-space-9) + var(--ui-space-8)), calc((100% - var(--ui-space-5)) / 2)), 1fr)
    );
  }

  p {
    max-inline-size: var(--ui-width-measure);
    margin: 0;
  }
</style>
