import { describe, expect, it } from 'vitest';
import type { PeriodSummary, SentimentCounts } from '../api/types';
import { headline } from './headline';

const period = (sentiment: SentimentCounts): PeriodSummary => ({
  period: 'A',
  range: { start: '2026-01-01', end: '2026-01-31' },
  videoCount: 3,
  videosSkipped: 0,
  commentCount: sentiment.praise + sentiment.neutral + sentiment.criticism,
  likeCount: 0,
  sentiment,
  videoCapHit: false,
  commentCapHitVideos: 0,
});
const result = (a: SentimentCounts, b: SentimentCounts) => ({ periods: { A: period(a), B: { ...period(b), period: 'B' as const } } });

describe('headline', () => {
  it.each([
    // [A counts, B counts, headline]
    [{ praise: 50, neutral: 30, criticism: 20 }, { praise: 60, neutral: 25, criticism: 15 }, 'Viewers got happier: “Loved it” up 10.0 points'],
    [{ praise: 60, neutral: 25, criticism: 15 }, { praise: 50, neutral: 30, criticism: 20 }, 'Viewers cooled off: “Loved it” down 10.0 points'],
    [{ praise: 50, neutral: 30, criticism: 20 }, { praise: 51, neutral: 22, criticism: 27 }, 'Complaints rose: “Not a fan” up 7.0 points'],
    [{ praise: 50, neutral: 20, criticism: 30 }, { praise: 49, neutral: 30, criticism: 21 }, 'Complaints fell: “Not a fan” down 9.0 points'],
    [{ praise: 50, neutral: 30, criticism: 20 }, { praise: 51, neutral: 30, criticism: 19 }, 'Mood held steady'],
  ])('%j -> %j: %s', (a, b, expected) => {
    expect(headline(result(a, b))).toBe(expected);
  });

  it('treats a move that rounds below 2 points as steady, and exactly 2.0 as a change', () => {
    expect(headline(result({ praise: 500, neutral: 300, criticism: 200 }, { praise: 519, neutral: 281, criticism: 200 }))).toBe(
      'Mood held steady',
    );
    expect(headline(result({ praise: 50, neutral: 30, criticism: 20 }, { praise: 52, neutral: 28, criticism: 20 }))).toBe(
      'Viewers got happier: “Loved it” up 2.0 points',
    );
  });

  it('gives a tie to "Loved it"', () => {
    expect(headline(result({ praise: 50, neutral: 30, criticism: 20 }, { praise: 55, neutral: 30, criticism: 15 }))).toMatch(
      /^Viewers got happier/,
    );
  });

  it('says which period has comments when one is empty', () => {
    const none = { praise: 0, neutral: 0, criticism: 0 };
    const some = { praise: 5, neutral: 3, criticism: 2 };
    expect(headline(result(none, some))).toBe('Only period B has comments to compare');
    expect(headline(result(some, none))).toBe('Only period A has comments to compare');
    expect(headline(result(none, none))).toBe('No comments to compare');
  });
});
