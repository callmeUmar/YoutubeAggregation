import type { PeriodId, Sentiment } from '../api/types';
import { moodColor, moodLabel } from '../lib/mood';
import './components.css';

/** A comment's mood: colour plus its label, so meaning never relies on colour alone. */
export function MoodPill({ sentiment }: { sentiment: Sentiment }) {
  return (
    <span className="pill" style={{ background: moodColor(sentiment) }}>
      {moodLabel(sentiment)}
    </span>
  );
}

export function PeriodTag({ period }: { period: PeriodId }) {
  return <span className="tag">Period {period}</span>;
}

/** Quiet marker that the numbers are generated demo data. Reads "Demo" on narrow phones. */
export function DemoChip() {
  return (
    <span className="chip">
      Demo<span className="chip__more"> data</span>
    </span>
  );
}
