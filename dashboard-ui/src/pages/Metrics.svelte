<script lang="ts">
  import type { MetricsData } from "../types.ts";

  const { data }: { data: MetricsData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
