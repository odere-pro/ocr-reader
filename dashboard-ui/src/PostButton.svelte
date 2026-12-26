<script lang="ts">
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';
  import type { Post } from './types.ts';

  const { action, label, csrf, run_id, seal = false }: Post = $props();
  let form: HTMLFormElement;
</script>

<form method="post" {action} bind:this={form}>
  <input type="hidden" name="csrf" value={csrf} />
  {#if run_id}<input type="hidden" name="run_id" value={run_id} />{/if}
  <Button {label} {seal} onclick={() => form.requestSubmit()} />
</form>
