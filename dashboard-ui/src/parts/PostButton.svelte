<script lang="ts">
  import Button from '@odere-pro/ui-components-kit-svelte/Button.svelte';

  type Props = { action: string; label: string; csrf: string; fields?: Record<string, string>; seal?: boolean };
  const { action, label, csrf, fields = {}, seal = false }: Props = $props();
  let form: HTMLFormElement;
</script>

<form method="post" {action} bind:this={form}>
  <input type="hidden" name="csrf" value={csrf} />
  {#each Object.entries(fields) as [name, value] (name)}<input type="hidden" {name} {value} />{/each}
  <Button {label} {seal} onclick={() => form.requestSubmit()} />
</form>
