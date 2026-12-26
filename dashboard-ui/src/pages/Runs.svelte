<script lang="ts">
  import type { RunsData } from "../types.ts";

  const { data }: { data: RunsData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
