import type { AnalysisResult, KeywordStat } from '../api/types';
import { share } from '../lib/format';

/*
 * "What notably changed": up to four cards from the keyword lists of A and B.
 *
 * Thresholds (each card must clear all of its own):
 * - Share changes (complaints, praise) need the term in BOTH top lists with at
 *   least MIN_MENTIONS comments in each period, and a move of SHARE_POINTS or
 *   more. Smaller samples or moves are mostly noise.
 * - Mention changes (rising, falling) need the bigger side to have at least
 *   MIN_MENTIONS comments, a change of MENTION_DELTA comments or more, AND at
 *   least a doubling (rising) or halving (falling).
 * - A term missing from the other period's top list has an unknown count there:
 *   at most one below that list's smallest count (or below the 5-comment
 *   minimum when the list is short). That upper bound is used to decide; the
 *   card then shows the exact count, fetched from the comments endpoint.
 * - Each term is used once; cards come in this order: fewer complaints, new or
 *   rising, more praise, falling. No card passes -> no cards.
 */
export const MIN_MENTIONS = 10;
export const SHARE_POINTS = 10;
export const MENTION_DELTA = 10;
/** Keyword lists only include terms with at least this many comments (backend MIN_MENTIONS). */
export const KEYWORD_FLOOR = 5;
const FULL_LIST = 10;

export type ChangeKind = 'fewerComplaints' | 'rising' | 'morePraise' | 'falling';

export interface NotableChange {
  kind: ChangeKind;
  term: string;
  title: string;
  /** The term's stats in each period's top list, or null when it isn't in that list. */
  a: KeywordStat | null;
  b: KeywordStat | null;
}

const pct = (k: KeywordStat, mood: 'praise' | 'criticism') => share(k.sentiment[mood], k.count) ?? 0;
const capitalize = (term: string) => term.charAt(0).toUpperCase() + term.slice(1);

/** Upper bound for a term's count in a period whose top list doesn't include it. */
function ceilingFor(list: readonly KeywordStat[]): number {
  return list.length >= FULL_LIST ? Math.min(...list.map((k) => k.count)) - 1 : KEYWORD_FLOOR - 1;
}

export function notableChanges({ keywords }: Pick<AnalysisResult, 'keywords'>): NotableChange[] {
  const inA = new Map(keywords.A.map((k) => [k.term, k]));
  const inB = new Map(keywords.B.map((k) => [k.term, k]));
  const used = new Set<string>();
  const cards: NotableChange[] = [];

  const best = <T,>(items: T[], score: (item: T) => number | null): T | null => {
    let top: T | null = null;
    let topScore = -Infinity;
    for (const item of items) {
      const s = score(item);
      if (s !== null && s > topScore) [top, topScore] = [item, s];
    }
    return top;
  };
  const inBoth = keywords.A.filter(
    (a) => !used.has(a.term) && a.count >= MIN_MENTIONS && (inB.get(a.term)?.count ?? 0) >= MIN_MENTIONS,
  );
  const add = (kind: ChangeKind, term: string, title: string) => {
    used.add(term);
    cards.push({ kind, term, title, a: inA.get(term) ?? null, b: inB.get(term) ?? null });
  };

  const complaints = best(inBoth, (a) => {
    const drop = pct(a, 'criticism') - pct(inB.get(a.term)!, 'criticism');
    return drop >= SHARE_POINTS ? drop : null;
  });
  if (complaints) add('fewerComplaints', complaints.term, `${capitalize(complaints.term)} complaints dropped`);

  const ceilingA = ceilingFor(keywords.A);
  const rising = best(
    keywords.B.filter((b) => !used.has(b.term)),
    (b) => {
      const before = inA.get(b.term)?.count ?? ceilingA;
      const grew = b.count - before;
      return b.count >= MIN_MENTIONS && grew >= MENTION_DELTA && b.count >= 2 * Math.max(before, 1) ? grew : null;
    },
  );
  if (rising) {
    const title = inA.has(rising.term)
      ? `${capitalize(rising.term)} comes up more often`
      : pct(rising, 'praise') >= 50
        ? `A new favourite topic: ${rising.term}`
        : `A new topic: ${rising.term}`;
    add('rising', rising.term, title);
  }

  const praise = best(
    inBoth.filter((a) => !used.has(a.term)),
    (a) => {
      const gain = pct(inB.get(a.term)!, 'praise') - pct(a, 'praise');
      return gain >= SHARE_POINTS ? gain : null;
    },
  );
  if (praise) add('morePraise', praise.term, `${capitalize(praise.term)} gets more praise`);

  const ceilingB = ceilingFor(keywords.B);
  const falling = best(
    keywords.A.filter((a) => !used.has(a.term)),
    (a) => {
      const after = inB.get(a.term)?.count ?? ceilingB;
      const fell = a.count - after;
      return a.count >= MIN_MENTIONS && fell >= MENTION_DELTA && after * 2 <= a.count ? fell : null;
    },
  );
  if (falling) add('falling', falling.term, `${capitalize(falling.term)} comes up less often`);

  return cards;
}
