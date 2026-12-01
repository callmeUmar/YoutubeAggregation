import type { Sentiment, SentimentCounts } from '../api/types';

const integer = new Intl.NumberFormat('en-US');

export function formatCount(value: number): string {
  return integer.format(value);
}

/** Share of `part` in `total` as a percentage, or null when total is 0. */
export function share(part: number, total: number): number | null {
  return total > 0 ? (part / total) * 100 : null;
}

export function formatPercent(value: number | null, digits = 1): string {
  return value === null ? '—' : `${value.toFixed(digits)}%`;
}

export function sentimentShare(counts: SentimentCounts, sentiment: Sentiment): number | null {
  return share(counts[sentiment], counts.praise + counts.neutral + counts.criticism);
}

/** When the YouTube quota resets, in the viewer's time zone: "Tue 12:00 AM PST". */
export function formatResetTime(iso: string): string {
  return new Intl.DateTimeFormat('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }).format(
    new Date(iso),
  );
}
