<script lang="ts">
  import type { ConfigData } from "../types.ts";

  const { data }: { data: ConfigData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
