import { describe, expect, it } from 'vitest';
import { SENTIMENTS } from '../api/types';
import { MOOD, MOODS, moodColor, moodLabel, moodOnColor } from './mood';

describe('mood mapping', () => {
  it('maps every API sentiment to its display label and token colour', () => {
    expect(Object.keys(MOOD).sort()).toEqual([...SENTIMENTS].sort());
    expect(SENTIMENTS.map(moodLabel)).toEqual(['Loved it', 'Meh', 'Not a fan']);
    expect(SENTIMENTS.map(moodColor)).toEqual(['var(--good)', 'var(--meh)', 'var(--bad)']);
    expect(SENTIMENTS.map(moodOnColor)).toEqual(['var(--on-good)', 'var(--on-meh)', 'var(--on-bad)']);
  });

  it('keeps the API values unchanged and in display order', () => {
    expect(MOODS).toEqual(['praise', 'neutral', 'criticism']);
  });
});
