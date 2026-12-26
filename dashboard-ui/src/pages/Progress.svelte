<script lang="ts">
  import type { ProgressData } from "../types.ts";

  const { data }: { data: ProgressData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
