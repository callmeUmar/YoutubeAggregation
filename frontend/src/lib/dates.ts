import type { DateRange } from '../api/types';

/**
 * Calendar-date helpers. Dates travel as ISO `YYYY-MM-DD` strings and are
 * treated as UTC midnights, so arithmetic never shifts across time zones.
 */

const DAY_MS = 86_400_000;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

export function isIsoDate(value: string): boolean {
  if (!ISO_DATE.test(value)) return false;
  const ms = Date.parse(`${value}T00:00:00Z`);
  return !Number.isNaN(ms) && toIsoDate(ms) === value;
}

export function parseIsoDate(value: string): number {
  return Date.parse(`${value}T00:00:00Z`);
}

export function toIsoDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  return toIsoDate(parseIsoDate(iso) + days * DAY_MS);
}

/** Number of calendar days covered by an inclusive range. */
export function rangeLengthDays(range: DateRange): number {
  return Math.round((parseIsoDate(range.end) - parseIsoDate(range.start)) / DAY_MS) + 1;
}

export function rangesOverlap(a: DateRange, b: DateRange): boolean {
  return a.start <= b.end && b.start <= a.end;
}

export function isWithin(iso: string, range: DateRange): boolean {
  const day = iso.slice(0, 10);
  return day >= range.start && day <= range.end;
}

/** Today's date in the viewer's local time zone, as `YYYY-MM-DD`. */
export function localToday(now: Date = new Date()): string {
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

const shortDate = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const longDate = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
  timeZone: 'UTC',
});

/** `Mar 4, 2026` */
export function formatDate(iso: string): string {
  return longDate.format(parseIsoDate(iso.slice(0, 10)));
}

/** `Mar 4` */
export function formatShortDate(iso: string): string {
  return shortDate.format(parseIsoDate(iso.slice(0, 10)));
}

/** `Mar 4 – Apr 2, 2026`, or with both years when they differ. */
export function formatRange(range: DateRange): string {
  const sameYear = range.start.slice(0, 4) === range.end.slice(0, 4);
  const start = sameYear ? formatShortDate(range.start) : formatDate(range.start);
  return `${start} – ${formatDate(range.end)}`;
}

export interface ComparisonPreset {
  id: string;
  label: string;
  days: number;
}

export const COMPARISON_PRESETS: readonly ComparisonPreset[] = [
  { id: '30', label: 'Last 30 days vs previous 30', days: 30 },
  { id: '90', label: 'Last 90 days vs previous 90', days: 90 },
  { id: '180', label: 'Last 180 days vs previous 180', days: 180 },
];

/** Period B ends today; period A is the same length immediately before it. */
export function presetRanges(days: number, today: string): { periodA: DateRange; periodB: DateRange } {
  const periodB = { start: addDays(today, -(days - 1)), end: today };
  const periodA = { start: addDays(periodB.start, -days), end: addDays(periodB.start, -1) };
  return { periodA, periodB };
}

/* ------------------------------------------------------------------ */
/* Step flow: per-period chips and the concept's date style            */
/* ------------------------------------------------------------------ */

export interface PeriodPreset {
  id: string;
  label: string;
  range: DateRange;
}

const year = (iso: string) => Number(iso.slice(0, 4));
const pad = (n: number) => String(n).padStart(2, '0');

/** The latest Jun 1 – Aug 31 that has fully ended. */
export function lastSummer(today: string): DateRange {
  const y = today > `${year(today)}-08-31` ? year(today) : year(today) - 1;
  return { start: `${y}-06-01`, end: `${y}-08-31` };
}

/** The latest Jan 1 – Mar 31 that has fully ended. */
export function janToMar(today: string): DateRange {
  const y = today > `${year(today)}-03-31` ? year(today) : year(today) - 1;
  return { start: `${y}-01-01`, end: `${y}-03-31` };
}

/** From the 1st of the month two months back, to today (concept: Sep 1 – Nov 29). */
export function lastThreeMonths(today: string): DateRange {
  const month = Number(today.slice(5, 7)) - 2;
  const start = month >= 1 ? `${year(today)}-${pad(month)}-01` : `${year(today) - 1}-${pad(month + 12)}-01`;
  return { start, end: today };
}

/** Today and the 30 days before it (concept: Oct 30 – Nov 29). */
export function lastThirtyDays(today: string): DateRange {
  return { start: addDays(today, -30), end: today };
}

/** The concept's chips: period A looks back at a season, period B at recent weeks. */
export function periodPresets(period: 'A' | 'B', today: string): PeriodPreset[] {
  return period === 'A'
    ? [
        { id: 'summer', label: 'Last summer (Jun–Aug)', range: lastSummer(today) },
        { id: 'q1', label: 'Jan to Mar', range: janToMar(today) },
      ]
    : [
        { id: '3m', label: 'Last 3 months', range: lastThreeMonths(today) },
        { id: '30d', label: 'Last 30 days', range: lastThirtyDays(today) },
      ];
}

const shortWithYear = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });

/** "Jun 4" in the current year (as in the concept), "Jun 4, 2025" otherwise. */
export function formatDay(iso: string, today: string): string {
  const day = iso.slice(0, 10);
  return year(day) === year(today) ? formatShortDate(day) : shortWithYear.format(parseIsoDate(day));
}

/** "Jun 1 to Aug 31" (concept summary rows), with years when not the current one. */
export function formatPeriod(range: DateRange, today: string): string {
  const sameYear = year(range.start) === year(range.end);
  const start = sameYear && year(range.start) !== year(today) ? formatShortDate(range.start) : formatDay(range.start, today);
  return `${start} to ${formatDay(range.end, today)}`;
}
