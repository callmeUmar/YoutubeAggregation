import type { PeriodId, Sentiment } from '../api/types';
import { moodColor, moodLabel, moodOnColor } from '../lib/mood';
import './components.css';

/** A comment's mood: colour plus its label, so meaning never relies on colour alone. */
export function MoodPill({ sentiment }: { sentiment: Sentiment }) {
  return (
    <span className="pill" style={{ background: moodColor(sentiment), color: moodOnColor(sentiment) }}>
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
      {/* A no-break space: .chip is a flex container, which drops a plain leading space. */}
      Demo<span className="chip__more">{'\u00a0'}data</span>
    </span>
  );
}
