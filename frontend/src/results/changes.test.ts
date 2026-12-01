import { describe, expect, it } from 'vitest';
import type { KeywordStat } from '../api/types';
import { notableChanges } from './changes';

const kw = (term: string, praise: number, neutral: number, criticism: number): KeywordStat => ({
  term,
  count: praise + neutral + criticism,
  sentiment: { praise, neutral, criticism },
});

describe('what notably changed', () => {
  it('picks one card of each kind, in order, from the concept-like data', () => {
    const cards = notableChanges({
      keywords: {
        A: [kw('editing', 98, 20, 22), kw('audio', 20, 33, 122), kw('intro', 15, 20, 50), kw('music', 20, 18, 32), kw('pacing', 20, 12, 20)],
        B: [kw('editing', 172, 22, 16), kw('tutorial', 104, 31, 15), kw('pacing', 84, 18, 18), kw('music', 60, 20, 35), kw('audio', 22, 16, 26)],
      },
    });
    expect(cards.map((c) => [c.kind, c.term, c.title])).toEqual([
      ['fewerComplaints', 'audio', 'Audio complaints dropped'],
      ['rising', 'tutorial', 'A new favourite topic: tutorial'],
      ['morePraise', 'pacing', 'Pacing gets more praise'],
      ['falling', 'intro', 'Intro comes up less often'],
    ]);
    expect(cards[1]!.a).toBeNull(); // not in A's list: its A count is fetched for the card
  });

  it('ignores small samples and small moves', () => {
    const cards = notableChanges({
      keywords: {
        A: [kw('mic', 3, 2, 4), kw('edit', 40, 20, 40)], // mic: under 10 mentions
        B: [kw('mic', 7, 1, 1), kw('edit', 44, 20, 36)], // edit: share moves of 4 points only
      },
    });
    expect(cards).toEqual([]);
  });

  it('needs a doubling and 10+ more comments to call a term rising', () => {
    const base = [kw('x', 5, 5, 5), kw('y', 5, 5, 5)];
    expect(notableChanges({ keywords: { A: [...base, kw('lights', 6, 3, 3)], B: [...base, kw('lights', 10, 7, 4)] } })).toEqual([]);
    const rising = notableChanges({ keywords: { A: [...base, kw('lights', 6, 3, 3)], B: [...base, kw('lights', 14, 6, 4)] } });
    expect(rising.map((c) => [c.kind, c.title])).toEqual([['rising', 'Lights comes up more often']]);
  });

  it('uses a term only once', () => {
    const cards = notableChanges({
      keywords: { A: [kw('audio', 10, 10, 80)], B: [kw('audio', 80, 10, 10)] }, // fewer complaints AND more praise
    });
    expect(cards.map((c) => c.kind)).toEqual(['fewerComplaints']);
  });
});
