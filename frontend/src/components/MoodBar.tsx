import type { SentimentCounts } from '../api/types';
import { MOODS, moodColor } from '../lib/mood';
import './components.css';

interface MoodBarProps {
  counts: SentimentCounts;
  /** 0–1: bar length relative to its container, so the bar can also encode volume. */
  scale?: number;
}

/**
 * Segmented bar (Loved it | Meh | Not a fan), segments sized by count.
 * Decorative: callers expose the same numbers as text or an accessible label.
 */
export function MoodBar({ counts, scale = 1 }: MoodBarProps) {
  const total = counts.praise + counts.neutral + counts.criticism;
  return (
    <span className="moodbar" style={{ width: `${Math.max(scale, 0.02) * 100}%` }} aria-hidden="true">
      {total > 0 &&
        MOODS.map((mood) =>
          counts[mood] > 0 ? <i key={mood} style={{ flex: counts[mood], background: moodColor(mood) }} /> : null,
        )}
    </span>
  );
}
