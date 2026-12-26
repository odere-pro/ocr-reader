<script lang="ts">
  import Listing from '../parts/Listing.svelte';
  import TableView from '../parts/TableView.svelte';
  import type { RunsData } from '../types.ts';

  const { data }: { data: RunsData } = $props();
</script>

<Listing {data} action="/runs" filled={data.table.rows.length > 0}>
  <TableView table={data.table} caption="Runs" empty="No runs." />
</Listing>
