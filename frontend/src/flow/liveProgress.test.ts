import { describe, expect, it } from 'vitest';
import type { AnalysisProgress, AnalysisUpdate } from '../api/types';
import { activeStep, details, estimateTimeLeft, freshness } from './liveProgress';

const progress = (patch: Partial<AnalysisProgress>): AnalysisProgress => ({
  phase: 'comments',
  videosDone: null,
  videosTotal: null,
  commentsFound: null,
  commentsLabeled: null,
  commentsToLabel: null,
  updatedAt: '2026-12-01T03:00:00Z',
  ...patch,
});
const running = (patch: Partial<AnalysisProgress>): AnalysisUpdate => ({
  status: 'running',
  step: null,
  progress: progress(patch),
});

describe('details under the active step', () => {
  it('reading comments: a live count, videos done, and an indeterminate bar (no fake percentage)', () => {
    expect(details(running({ videosDone: 18, videosTotal: 42, commentsFound: 3240 }))).toEqual({
      text: '3,240 comments found · 18 of 42 videos',
      bar: { kind: 'indeterminate' },
    });
  });

  it('reading the mood: numbers and a real bar, never 100% before the end', () => {
    expect(details(running({ phase: 'mood', commentsLabeled: 6120, commentsToLabel: 14501 }))).toEqual({
      text: '6,120 of 14,501 · 42%',
      bar: { kind: 'determinate', value: 6120, max: 14501, percent: 42 },
    });
    expect(details(running({ phase: 'mood', commentsLabeled: 14500, commentsToLabel: 14501 })).text).toBe(
      '14,500 of 14,501 · 99%',
    );
  });

  it('reading the mood when every comment was labeled before: no bar', () => {
    expect(details(running({ phase: 'mood', commentsLabeled: 0, commentsToLabel: 0 }))).toEqual({
      text: 'Every comment was read before',
      bar: null,
    });
  });

  it('queued, finding videos and putting results together: no numbers', () => {
    expect(details({ status: 'queued', step: 'Queued', progress: null })).toEqual({ text: 'Waiting to start', bar: null });
    expect(details(running({ phase: 'videos' }))).toEqual({ text: null, bar: null });
    expect(details(running({ phase: 'keywords' }))).toEqual({ text: null, bar: null });
  });

  it('the active step follows the phase; waiting counts as the first; done has none', () => {
    expect(activeStep({ status: 'queued', step: null, progress: null })).toBe(0);
    expect(activeStep(running({ phase: 'mood' }))).toBe(2);
    expect(activeStep({ status: 'done', step: 'Done', progress: progress({ phase: 'keywords' }) })).toBe(-1);
  });
});

describe('time left', () => {
  const start = { at: 0, labeled: 0 };

  it('needs 30 s of data and some progress first', () => {
    expect(estimateTimeLeft(start, { at: 29_999, labeled: 2_999 }, 57_000)).toBeNull();
    expect(estimateTimeLeft(start, { at: 60_000, labeled: 0 }, 57_000)).toBeNull();
  });

  it('is rounded to whole minutes', () => {
    // 100 comments/s; 54,000 left = 540 s.
    expect(estimateTimeLeft(start, { at: 30_000, labeled: 3_000 }, 57_000)).toBe('about 9 min left');
    // 89 s left rounds to 1 min, 91 s to 2.
    expect(estimateTimeLeft(start, { at: 30_000, labeled: 3_000 }, 3_000 + 8_900)).toBe('about 1 min left');
    expect(estimateTimeLeft(start, { at: 30_000, labeled: 3_000 }, 3_000 + 9_100)).toBe('about 2 min left');
  });

  it('reads "less than a minute" near the end', () => {
    expect(estimateTimeLeft(start, { at: 30_000, labeled: 3_000 }, 3_000 + 5_900)).toBe('less than a minute left');
    expect(estimateTimeLeft(start, { at: 90_000, labeled: 9_000 }, 9_000)).toBe('less than a minute left');
  });
});

describe('freshness', () => {
  it('says "just now" until 30 s pass without new progress, then how long ago', () => {
    expect(freshness(0)).toBe('Updated just now');
    expect(freshness(29_999)).toBe('Updated just now');
    expect(freshness(40_000)).toBe('Last update 40s ago');
    expect(freshness(125_000)).toBe('Last update 2 min ago');
  });
});
