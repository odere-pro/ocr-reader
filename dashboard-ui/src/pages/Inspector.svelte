<script lang="ts">
  import type { InspectorData } from "../types.ts";

  const { data }: { data: InspectorData } = $props();
</script>

<pre>{JSON.stringify(data, null, 2)}</pre>
