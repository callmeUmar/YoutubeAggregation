import type { AnalysisResult } from '../api/types';
import { sentimentShare } from '../lib/format';

/**
 * Moves smaller than this (in percentage points, after rounding to 0.1)
 * read as "Mood held steady": with typical channel volumes a 1–2 point
 * wobble is noise, not a change worth a headline.
 */
export const STEADY_POINTS = 2;

/**
 * The finding, stated as a headline. Rules:
 * 1. If a period has no comments, say which one has them.
 * 2. Compare the change in "Loved it" share and in "Not a fan" share
 *    (B minus A, in points). Take the bigger move; a tie goes to "Loved it".
 * 3. Under STEADY_POINTS: "Mood held steady".
 * 4. Otherwise, by direction:
 *    "Loved it" up   -> Viewers got happier: "Loved it" up 9.5 points
 *    "Loved it" down -> Viewers cooled off: "Loved it" down 9.5 points
 *    "Not a fan" up   -> Complaints rose: "Not a fan" up 4.2 points
 *    "Not a fan" down -> Complaints fell: "Not a fan" down 4.2 points
 */
export function headline({ periods: { A, B } }: Pick<AnalysisResult, 'periods'>): string {
  if (A.commentCount === 0 && B.commentCount === 0) return 'No comments to compare';
  if (A.commentCount === 0) return 'Only period B has comments to compare';
  if (B.commentCount === 0) return 'Only period A has comments to compare';

  const change = (mood: 'praise' | 'criticism') =>
    Math.round(((sentimentShare(B.sentiment, mood) ?? 0) - (sentimentShare(A.sentiment, mood) ?? 0)) * 10) / 10;
  const praise = change('praise');
  const criticism = change('criticism');
  const [mood, delta] = Math.abs(praise) >= Math.abs(criticism) ? (['praise', praise] as const) : (['criticism', criticism] as const);
  if (Math.abs(delta) < STEADY_POINTS) return 'Mood held steady';

  const points = `${Math.abs(delta).toFixed(1)} points`;
  if (mood === 'praise') {
    return delta > 0 ? `Viewers got happier: “Loved it” up ${points}` : `Viewers cooled off: “Loved it” down ${points}`;
  }
  return delta > 0 ? `Complaints rose: “Not a fan” up ${points}` : `Complaints fell: “Not a fan” down ${points}`;
}
