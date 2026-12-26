<script lang="ts">
  const { text }: { text: string } = $props();
  const scrollBox = { role: 'region', 'aria-label': 'Full text', tabindex: 0 };
</script>

<pre {...scrollBox}>{text}</pre>

<style>
  pre {
    max-block-size: 30vh;
    overflow: auto;
    font-family: var(--ui-font-mono);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
</style>
