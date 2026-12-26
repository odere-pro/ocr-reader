<script lang="ts">
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import Jobs from '../parts/Jobs.svelte';
  import SaidNote from '../parts/SaidNote.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { ProgressData } from '../types.ts';

  const { data }: { data: ProgressData } = $props();
</script>

{#if data.said && !data.said.ok}<SaidNote said={data.said} />{/if}
<Section id="in-progress" title="In progress">
  <Jobs jobs={data.jobs} csrf={data.csrf} />
</Section>
<Section id="last-finished" title="Last finished">
  <TableView table={data.finished} caption="Last finished" empty="No file is finished yet." />
</Section>
