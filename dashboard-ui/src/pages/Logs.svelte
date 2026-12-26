<script lang="ts">
  import Events from '../parts/Events.svelte';
  import Listing from '../parts/Listing.svelte';
  import type { LogsData } from '../types.ts';

  const { data }: { data: LogsData } = $props();
</script>

<Listing {data} action="/logs" filled={data.events.length > 0}>
  <Events events={data.events} />
</Listing>
