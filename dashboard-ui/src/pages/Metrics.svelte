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
{#each data.groups as { name, help, tiles } (name)}
  <Section id={`group-${slug(name)}`} title={name}>
    <p>{help}</p>
    <StatTiles {tiles} />
  </Section>
{/each}
{#each data.tables as { title, help, table } (title)}
  <Section id={`table-${slug(title)}`} {title}>
    <p>{help}</p>
    <TableView {table} caption={title} />
  </Section>
{/each}
