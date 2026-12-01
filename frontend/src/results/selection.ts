import type { CommentFilter, PeriodId, Sentiment, TrendBucket, TrendGranularity } from '../api/types';
import { formatRange } from '../lib/dates';
import { formatCount } from '../lib/format';
import { moodLabel } from '../lib/mood';

/** What the user clicked to ask "which comments are behind this number?". */
export type EvidenceSelection =
  /** A keyword row (one period) or a change card (period null: both periods). */
  | { kind: 'keyword'; period: PeriodId | null; term: string }
  /** A segment of an overall-mood bar. */
  | { kind: 'sentiment'; period: PeriodId; sentiment: Sentiment }
  /** A point of the week-by-week chart. */
  | { kind: 'bucket'; period: PeriodId; bucket: TrendBucket; granularity: TrendGranularity };

export function selectionId(selection: EvidenceSelection): string {
  switch (selection.kind) {
    case 'keyword':
      return `keyword:${selection.period ?? '*'}:${selection.term}`;
    case 'sentiment':
      return `sentiment:${selection.period}:${selection.sentiment}`;
    case 'bucket':
      return `bucket:${selection.period}:${selection.bucket.index}`;
  }
}

/** The comments filter for a selection; a mood chip in the drawer narrows it further. */
export function selectionToFilter(selection: EvidenceSelection, mood: Sentiment | null): CommentFilter {
  const filter: CommentFilter = {};
  if (selection.period) filter.period = selection.period;
  if (selection.kind === 'keyword') filter.keyword = selection.term;
  if (selection.kind === 'bucket') {
    filter.videoPublishedFrom = selection.bucket.start;
    filter.videoPublishedTo = selection.bucket.end;
  }
  const effective = selection.kind === 'sentiment' ? selection.sentiment : mood;
  if (effective) filter.sentiment = effective;
  return filter;
}

export function bucketLabel(granularity: TrendGranularity, index: number): string {
  return `${granularity === 'week' ? 'Week' : 'Block'} ${index + 1}`;
}

/** The drawer's title: the term or the filter, in quotes. */
export function selectionTitle(selection: EvidenceSelection): string {
  switch (selection.kind) {
    case 'keyword':
      return `“${selection.term}”`;
    case 'sentiment':
      return `“${moodLabel(selection.sentiment)}”`;
    case 'bucket':
      return `“${bucketLabel(selection.granularity, selection.bucket.index)} of ${selection.period}”`;
  }
}

/** The drawer's sentence under the title, e.g. "175 comments mention it. Showing the most liked." */
export function selectionSummary(selection: EvidenceSelection, total: number, mood: Sentiment | null): string {
  const n = `${formatCount(total)} ${mood ? `“${moodLabel(mood)}” ` : ''}${total === 1 ? 'comment' : 'comments'}`;
  const where = selection.period ? ` in period ${selection.period}` : '';
  switch (selection.kind) {
    case 'keyword':
      return `${n} ${total === 1 ? 'mentions' : 'mention'} it${where}. Showing the most liked.`;
    case 'sentiment':
      return `${formatCount(total)} ${total === 1 ? 'comment' : 'comments'}${where}. Showing the most liked.`;
    case 'bucket':
      return `${n} on videos published ${formatRange(selection.bucket)}. Showing the most liked.`;
  }
}
