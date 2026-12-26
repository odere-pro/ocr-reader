<script lang="ts">
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import StatTiles from '@odere-pro/ui-components-kit-svelte/StatTiles.svelte';
  import DailyCharts from '../parts/DailyCharts.svelte';
  import Jobs from '../parts/Jobs.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { OverviewData } from '../types.ts';

  const { data }: { data: OverviewData } = $props();
</script>

<StatTiles tiles={data.tiles} />
<div>
  <Section id="in-progress" title="In progress">
    <Jobs jobs={data.jobs} csrf={data.csrf} />
  </Section>
  <Section id="daily" title="Daily">
    <DailyCharts days={data.days} />
  </Section>
  <Section id="services" title="Services">
    <TableView table={data.services} caption="Services" empty="No server has reported yet." />
  </Section>
  <Section id="recent-runs" title="Recent runs">
    <TableView table={data.recent} caption="Recent runs" empty="No runs yet." />
  </Section>
</div>
