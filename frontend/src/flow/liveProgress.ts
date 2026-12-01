import type { AnalysisProgress, AnalysisUpdate, Phase } from '../api/types';
import { formatCount } from '../lib/format';

/** The checklist on the analyzing screen: one line per job phase, in order. */
export const STEPS: ReadonlyArray<{ phase: Phase; label: string }> = [
  { phase: 'videos', label: 'Finding videos' },
  { phase: 'comments', label: 'Reading comments' },
  { phase: 'mood', label: 'Reading the mood of comments' },
  { phase: 'keywords', label: 'Putting results together' },
];

/** Live details appear only if the job is still running after this long (cached runs finish sooner). */
export const SHOW_AFTER_MS = 1000;
/** Without new progress for this long, "Updated just now" becomes "Last update 40s ago". */
export const STALE_AFTER_MS = 30_000;
/** Screen readers hear the details at most this often (phase changes are announced at once). */
export const ANNOUNCE_EVERY_MS = 15_000;
/** The time-left estimate needs this much labeling data first. */
export const ESTIMATE_AFTER_MS = 30_000;

/** Index of the step running now; -1 when done. While queued the first step is the one waiting. */
export function activeStep(update: AnalysisUpdate): number {
  if (update.status === 'done') return -1;
  return update.progress ? STEPS.findIndex((s) => s.phase === update.progress?.phase) : 0;
}

export type Bar = { kind: 'indeterminate' } | { kind: 'determinate'; value: number; max: number; percent: number };

export interface Details {
  /** The numbers line, e.g. "3,240 comments found · 18 of 42 videos". */
  text: string | null;
  bar: Bar | null;
}

/** What to show under the active step for this progress (time left and freshness are added by the caller). */
export function details(update: AnalysisUpdate): Details {
  const p = update.progress;
  if (!p) return { text: update.status === 'queued' ? 'Waiting to start' : null, bar: null };
  switch (p.phase) {
    case 'comments': {
      const found = `${formatCount(p.commentsFound ?? 0)} comments found`;
      const videos = p.videosTotal ? ` · ${formatCount(p.videosDone ?? 0)} of ${formatCount(p.videosTotal)} videos` : '';
      // The total number of comments isn't known until every video is read: no percentage.
      return { text: found + videos, bar: { kind: 'indeterminate' } };
    }
    case 'mood': {
      const max = p.commentsToLabel ?? 0;
      if (max === 0) return { text: 'Every comment was read before', bar: null };
      const value = Math.min(p.commentsLabeled ?? 0, max);
      const percent = Math.floor((value / max) * 100);
      return {
        text: `${formatCount(value)} of ${formatCount(max)} · ${percent}%`,
        bar: { kind: 'determinate', value, max, percent },
      };
    }
    default:
      return { text: null, bar: null };
  }
}

export interface Sample {
  /** Server time of the sample (`updatedAt`), in ms. */
  at: number;
  labeled: number;
}

/**
 * "about 9 min left", from the labeling rate between the first sample of the
 * mood phase and the latest one. Null until there are 30 s of data. Rounded to
 * whole minutes; under a minute it reads "less than a minute left".
 */
export function estimateTimeLeft(first: Sample, latest: Sample, total: number): string | null {
  const elapsed = latest.at - first.at;
  const done = latest.labeled - first.labeled;
  if (elapsed < ESTIMATE_AFTER_MS || done <= 0) return null;
  const secondsLeft = ((total - latest.labeled) * elapsed) / done / 1000;
  if (secondsLeft < 60) return 'less than a minute left';
  return `about ${Math.round(secondsLeft / 60)} min left`;
}

/** "Updated just now", or "Last update 40s ago" once nothing new has arrived for 30 s. */
export function freshness(quietMs: number): string {
  if (quietMs < STALE_AFTER_MS) return 'Updated just now';
  const seconds = Math.floor(quietMs / 1000);
  return seconds < 60 ? `Last update ${seconds}s ago` : `Last update ${Math.floor(seconds / 60)} min ago`;
}

/** What changing means for "new progress": any count, the phase, the status or the server's timestamp. */
export function signature(update: AnalysisUpdate): string {
  return JSON.stringify([update.status, update.progress]);
}

export function sampleOf(p: AnalysisProgress): Sample | null {
  const at = Date.parse(p.updatedAt);
  return p.phase === 'mood' && p.commentsToLabel && p.commentsLabeled !== null && !Number.isNaN(at)
    ? { at, labeled: p.commentsLabeled }
    : null;
}
