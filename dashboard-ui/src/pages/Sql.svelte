<script lang="ts">
  import type { SqlData } from "../types.ts";

  const { data }: { data: SqlData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
