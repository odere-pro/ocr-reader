<script lang="ts">
  import BarChart from '@odere-pro/ui-components-kit-svelte/BarChart.svelte';
  import Figure from '@odere-pro/ui-components-kit-svelte/Figure.svelte';
  import LineChart from '@odere-pro/ui-components-kit-svelte/LineChart.svelte';
  import { DAYS_SHOWN, jobBars, latestDays, ratePoints, type Day } from './DailySeries.ts';

  const { days }: { days: Day[] } = $props();
  const shown = $derived(latestDays(days));
  const bars = $derived(jobBars(shown));
  const rates = $derived(ratePoints(shown));
  const span = $derived(days.length > DAYS_SHOWN ? ` Only the last ${DAYS_SHOWN} days with runs show.` : '');
</script>

{#if bars.length === 0}
  <p>No runs yet.</p>
{:else}
  <div class="charts">
    <Figure caption={`Jobs for each day. The marked bar is the latest day.${span}`}>
      <BarChart title="Jobs for each day" steps={bars} marked={bars.length - 1} texts={{ budget: 'Jobs' }} />
    </Figure>
    {#if rates.length < 2}
      <p>The straight-through rate shows as a line after 2 days with a rate.</p>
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
  .charts {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, calc(var(--ui-space-9) * 2)), 1fr));
    gap: var(--ui-space-6);
    align-items: end;
  }

  p {
    margin: 0;
    color: var(--ui-color-muted);
  }
</style>
