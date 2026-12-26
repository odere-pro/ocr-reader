<script lang="ts">
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import Jobs from '../parts/Jobs.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { ProgressData } from '../types.ts';

  const { data }: { data: ProgressData } = $props();
  const failure = $derived(data.said?.ok === false ? data.said : null);
</script>

{#if failure}
  <ErrorNote errorLabel="Error." message={failure.text || 'The action did not work. Try again.'} detail={failure.at} />
{/if}
<div>
  <Section id="in-progress" title="In progress">
    <Jobs jobs={data.jobs} csrf={data.csrf} />
  </Section>
  <Section id="last-finished" title="Last finished">
    <TableView table={data.finished} caption="Last finished" empty="No file is finished yet." />
  </Section>
</div>
