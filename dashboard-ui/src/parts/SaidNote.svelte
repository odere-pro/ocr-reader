<script lang="ts">
  import Callout from '@odere-pro/ui-components-kit-svelte/Callout.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import type { Said } from '../types.ts';

  const { said }: { said: Said } = $props();
  const text = $derived(said.text || 'No details were given.');
</script>

{#if said.ok}
  <Callout label={`Done at ${said.at}`} icon="check"><p>{text}</p></Callout>
{:else}
  <ErrorNote errorLabel="Error" message={text} detail={said.at} />
{/if}
