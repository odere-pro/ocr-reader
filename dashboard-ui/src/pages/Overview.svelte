<script lang="ts">
  import type { OverviewData } from "../types.ts";

  const { data }: { data: OverviewData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
