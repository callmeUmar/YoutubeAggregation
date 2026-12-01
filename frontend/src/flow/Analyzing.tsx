import { useEffect, useRef } from 'react';
import { type AnalysisProgress, PHASES, type Phase } from '../api/types';
import { prefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import { formatCount } from '../lib/format';
import './Steps.css';

/** The concept's checklist, one line per job phase (AnalysisJob.phase), in order. */
const TICKS: ReadonlyArray<{ phase: Phase; text: (commentsFound: number | null) => string }> = [
  { phase: 'videos', text: () => 'Finding videos in both periods' },
  {
    phase: 'comments',
    text: (found) => (found ? `Reading ${formatCount(found)} comments and replies` : 'Reading comments and replies'),
  },
  { phase: 'mood', text: () => 'Reading the mood of each comment' },
  { phase: 'keywords', text: () => 'Finding what people talk about' },
];

/**
 * "Reading the comments…": a thin red bar for `progress`, and a line ticked
 * once the job has moved past its phase (all ticked when done).
 */
export function Analyzing({ progress }: { progress: AnalysisProgress }) {
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    ref.current?.scrollIntoView?.({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'center' });
  }, []);

  const reached = progress.status === 'done' ? PHASES.length : progress.phase ? PHASES.indexOf(progress.phase) : -1;
  return (
    <section ref={ref} className="run" aria-labelledby="run-title" aria-busy={progress.status !== 'done'}>
      <h2 id="run-title">Reading the comments…</h2>
      <div
        className="meter"
        role="progressbar"
        aria-labelledby="run-title"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress.progress}
      >
        <i style={{ width: `${Math.max(progress.progress, 4)}%` }} />
      </div>
      <ul className="ticks" aria-live="polite">
        {TICKS.map((tick, i) => {
          const ok = i < reached;
          return (
            <li key={tick.phase} className={ok ? 'ok' : undefined}>
              {tick.text(progress.commentsFound)}
              {ok && <span className="visually-hidden"> (done)</span>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
