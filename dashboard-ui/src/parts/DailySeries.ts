import type { OverviewData } from '../types.ts';

export type Day = OverviewData['days'][number];
export type Point = { label: string; value: number };

export const DAYS_SHOWN = 7;

const dayLabel = (day: string): string => day.slice(5) || day;
const percent = (rate: number): number => Math.round(rate * 1000) / 10;

export const latestDays = (days: Day[]): Day[] => days.slice(-DAYS_SHOWN);

export const jobBars = (days: Day[]): Point[] => days.map(({ day, jobs }) => ({ label: dayLabel(day), value: jobs }));

export const ratePoints = (days: Day[]): Point[] =>
  days.flatMap(({ day, straight_through_rate: rate }) =>
    rate === null ? [] : [{ label: dayLabel(day), value: percent(rate) }],
  );
