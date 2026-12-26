<script lang="ts">
  import type { LogsData } from "../types.ts";

  const { data }: { data: LogsData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
