import { SENTIMENTS, type Sentiment } from '../api/types';

/**
 * The one place that maps API sentiment values to what people see.
 * The API keeps praise / neutral / criticism; the UI says "Loved it",
 * "Meh" and "Not a fan", in the mood colours from the design tokens.
 */
export const MOOD: Readonly<Record<Sentiment, { label: string; color: string }>> = {
  praise: { label: 'Loved it', color: 'var(--good)' },
  neutral: { label: 'Meh', color: 'var(--meh)' },
  criticism: { label: 'Not a fan', color: 'var(--bad)' },
};

/** Display order: Loved it, Meh, Not a fan. */
export const MOODS: readonly Sentiment[] = SENTIMENTS;

export const moodLabel = (sentiment: Sentiment): string => MOOD[sentiment].label;
export const moodColor = (sentiment: Sentiment): string => MOOD[sentiment].color;
