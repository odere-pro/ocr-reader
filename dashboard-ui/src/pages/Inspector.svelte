<script lang="ts">
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import PostButton from '../parts/PostButton.svelte';
  import SaidNote from '../parts/SaidNote.svelte';
  import type { InspectorData } from '../types.ts';

  const { data }: { data: InspectorData } = $props();
</script>

<p role="status">{data.text}</p>
{#if data.said && !data.said.ok}<SaidNote said={data.said} />{/if}
{#if data.url}
  <p>
    <Link
      href={data.url}
      label="Open the MCP Inspector"
      target="_blank"
      rel="noreferrer noopener"
      externalHint="(opens in a new tab)"
    />
  </p>
{/if}
{#if data.action === 'on'}
  <PostButton action="/inspector/on" label="Turn on" csrf={data.csrf} seal />
{:else if data.action === 'off'}
  <PostButton action="/inspector/off" label="Turn off" csrf={data.csrf} />
{/if}

<style>
  p {
    margin: 0;
  }
</style>
