<script lang="ts">
  import Callout from '@odere-pro/ui-components-kit-svelte/Callout.svelte';
  import CopyButton from '@odere-pro/ui-components-kit-svelte/CopyButton.svelte';
  import ErrorNote from '@odere-pro/ui-components-kit-svelte/ErrorNote.svelte';
  import Link from '@odere-pro/ui-components-kit-svelte/Link.svelte';
  import List from '@odere-pro/ui-components-kit-svelte/List.svelte';
  import Section from '@odere-pro/ui-components-kit-svelte/Section.svelte';
  import StatTiles from '@odere-pro/ui-components-kit-svelte/StatTiles.svelte';
  import DailyCharts from './DailyCharts.svelte';
  import Form from './Form.svelte';
  import PostButton from './PostButton.svelte';
  import TableView from './TableView.svelte';
  import type { Block } from './types.ts';

  const { block }: { block: Block } = $props();
  const { title, text, code, live, callout, error, link, post, form, pager, tiles, days, table, empty, copy, lists } =
    $derived(block);
  const idOf = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  const newTab = { target: '_blank', rel: 'noreferrer noopener', externalHint: '(opens in a new tab)' };
</script>

{#snippet body()}
  {#if text}<p role={live ? 'status' : undefined}>{text}{#if code}<code>{code}</code>{/if}</p>{/if}
  {#if callout}<Callout label={callout.label} icon={callout.icon}>{#if callout.text}<p>{callout.text}</p>{/if}</Callout>{/if}
  {#if error}<ErrorNote errorLabel="Error" {...error} />{/if}
  {#if link}<p><Link href={link.href} label={link.label} {...link.newTab ? newTab : {}} /></p>{/if}
  {#if post}<PostButton {...post} />{/if}
  {#if form}<Form {...form} />{/if}
  {#if tiles?.length}<StatTiles {tiles} />{/if}
  {#if days}<DailyCharts {days} />{/if}
  {#if table?.rows.length}
    <TableView {table} caption={title ?? 'Rows'} />
  {:else if table}
    <p class="muted">{empty ?? 'No data yet.'}</p>
  {/if}
  {#if pager}
    <nav aria-label="Pages of the list" class="row muted">
      {#each pager.links as { label, href } (label)}
        {#if href}<Link {href} {label} />{:else}<span>{label}</span>{/if}
      {/each}
      <span>{pager.note}</span>
    </nav>
  {/if}
  {#if copy}
    <CopyButton label="Copy" done="Copied" error="Select the text" errorLabel="Error" description="the metadata">
      <pre><code>{copy}</code></pre>
    </CopyButton>
  {/if}
  {#if lists}
    <div class="columns">
      {#each lists as { title, items } (title)}
        <Section id={`list-${idOf(title)}`} {title} level={3}>
          <List>
            {#snippet itemsContent()}
              {#each items as item}<li>{#if typeof item === 'string'}{item}{:else}<Link {...item} />{/if}</li>{/each}
            {/snippet}
          </List>
        </Section>
      {/each}
    </div>
  {/if}
{/snippet}

{#if title}<Section id={idOf(title)} {title}>{@render body()}</Section>{:else}{@render body()}{/if}
