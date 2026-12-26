<script lang="ts">
  import BarChart from '@odere-pro/ui-components-kit-svelte/BarChart.svelte';
  import Figure from '@odere-pro/ui-components-kit-svelte/Figure.svelte';
  import LineChart from '@odere-pro/ui-components-kit-svelte/LineChart.svelte';
  import type { OverviewData } from '../types.ts';

  const { days }: { days: OverviewData['days'] } = $props();
  const DAYS_SHOWN = 7;
  const shown = $derived(days.slice(-DAYS_SHOWN).map((day) => ({ ...day, label: day.day.slice(5) })));
  const bars = $derived(shown.map(({ label, jobs }) => ({ label, value: jobs })));
  const rates = $derived(
    shown.flatMap(({ label, straight_through_rate: rate }) =>
      rate === null ? [] : [{ label, value: Math.round(rate * 1000) / 10 }],
    ),
  );
  const span = $derived(days.length > DAYS_SHOWN ? ` Only the last ${DAYS_SHOWN} days with runs show.` : '');
</script>

{#if bars.length === 0}
  <p class="muted">No runs yet.</p>
{:else}
  <div>
    <Figure caption={`Jobs for each day. The marked bar is the latest day.${span}`}>
      <BarChart title="Jobs for each day" steps={bars} marked={bars.length - 1} texts={{ budget: 'Jobs' }} />
    </Figure>
    {#if rates.length < 2}
      <p class="muted">The straight-through rate shows as a line after 2 days with a rate.</p>
    {:else}
      <Figure caption="Share of files that need no person. Higher is better.">
        <LineChart
          title="Straight-through rate, %"
          points={rates}
          unit="%"
          texts={{ current: 'latest', time: 'Day', value: 'Straight-through rate' }}
        />
      </Figure>
    {/if}
  </div>
{/if}

<style>
  div {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
    gap: var(--ui-space-6);
    align-items: end;
  }
</style>
