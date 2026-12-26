<script lang="ts">
  import type { RunData } from "../types.ts";

  const { data }: { data: RunData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
