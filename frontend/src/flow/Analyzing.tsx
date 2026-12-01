import { useEffect, useRef, useState } from 'react';
import type { AnalysisUpdate } from '../api/types';
import { prefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import { formatCount } from '../lib/format';
import {
  ANNOUNCE_EVERY_MS,
  type Bar,
  type Sample,
  SHOW_AFTER_MS,
  STEPS,
  activeStep,
  details,
  estimateTimeLeft,
  freshness,
  sampleOf,
  signature,
} from './liveProgress';
import './Steps.css';

interface Clock {
  /** About when the screen appeared (client time, ms). */
  start: number;
  now: number;
}

/** Ticks every second, starting 1 s after mount; null before, which keeps fast (cached) runs free of details. */
function useClock(): Clock | null {
  const [clock, setClock] = useState<Clock | null>(null);
  useEffect(() => {
    const tick = () => {
      const now = Date.now();
      setClock((c) => ({ start: c?.start ?? now - SHOW_AFTER_MS, now }));
    };
    let interval: ReturnType<typeof setInterval> | undefined;
    const first = setTimeout(() => {
      tick();
      interval = setInterval(tick, 1000);
    }, SHOW_AFTER_MS);
    return () => {
      clearTimeout(first);
      clearInterval(interval);
    };
  }, []);
  return clock;
}

/**
 * "Reading the comments…": the checklist, one line per job phase, ticked once
 * the job has moved past it. Under the active line, after the first second:
 * the live numbers, a bar (indeterminate while comments are being found,
 * determinate while their mood is read), the time left and when the job last
 * reported progress. Screen readers hear a phase change at once and the
 * numbers at most every 15 s.
 */
export function Analyzing({ update }: { update: AnalysisUpdate }) {
  const ref = useRef<HTMLElement>(null);
  const clock = useClock();

  useEffect(() => {
    ref.current?.scrollIntoView?.({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'center' });
  }, []);

  const active = activeStep(update);
  const reached = update.status === 'done' ? STEPS.length : active;
  const shown = details(update);

  // When progress last changed, on the client's clock (null: before the clock started).
  const current = signature(update);
  const [change, setChange] = useState<{ signature: string; at: number | null }>({ signature: current, at: null });
  if (change.signature !== current) setChange({ signature: current, at: clock?.now ?? null });
  const quietMs = clock ? clock.now - (change.at ?? clock.start) : 0;

  // Time left: the labeling rate since the first sample of this mood phase (server timestamps).
  const sample = update.progress ? sampleOf(update.progress) : null;
  const [first, setFirst] = useState<Sample | null>(null);
  if (sample && !first) setFirst(sample);
  if (!sample && first) setFirst(null);
  const total = update.progress?.commentsToLabel ?? 0;
  const timeLeft = sample && first ? estimateTimeLeft(first, sample, total) : null;
  const numbers = [shown.text, timeLeft].filter(Boolean).join(' · ');

  // Announcements: the step at once when it changes; its numbers at most every 15 s.
  const step = active === -1 ? null : STEPS[active];
  const key = step ? `${step.phase}${update.progress ? '' : ':queued'}` : 'done';
  const spoken = step ? [step.label, numbers.replaceAll(' · ', ', ')].filter(Boolean).join(': ') : '';
  const [said, setSaid] = useState<{ key: string; text: string; at: number | null }>({ key, text: '', at: null });
  if (said.key !== key) {
    setSaid({ key, text: step?.label ?? '', at: clock?.now ?? null });
  } else if (clock && spoken !== said.text && clock.now - (said.at ?? clock.start) >= ANNOUNCE_EVERY_MS) {
    setSaid({ key, text: spoken, at: clock.now });
  }

  return (
    <section ref={ref} className="run" aria-labelledby="run-title" aria-busy={update.status !== 'done'}>
      <h2 id="run-title">Reading the comments…</h2>
      <ul className="ticks">
        {STEPS.map((s, i) => {
          const ok = i < reached;
          const now = i === active;
          return (
            <li key={s.phase} className={ok ? 'ok' : now ? 'now' : undefined} aria-current={now ? 'step' : undefined}>
              <span id={`run-step-${s.phase}`}>{s.label}</span>
              {ok && <span className="visually-hidden"> (done)</span>}
              {now && clock && (
                <div className="live">
                  {shown.bar && <ProgressBar bar={shown.bar} labelledBy={`run-step-${s.phase}`} />}
                  {numbers && <span className="live__numbers">{numbers}</span>}
                  <span className="live__fresh">{freshness(quietMs)}</span>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <p className="visually-hidden" role="status" aria-live="polite" aria-atomic="true">
        {said.text}
      </p>
    </section>
  );
}

function ProgressBar({ bar, labelledBy }: { bar: Bar; labelledBy: string }) {
  if (bar.kind === 'indeterminate') {
    // Total unknown: no aria-valuenow (assistive tech reports it as busy, not as 0%).
    return (
      <div className="live__bar live__bar--busy" role="progressbar" aria-labelledby={labelledBy}>
        <i />
      </div>
    );
  }
  return (
    <div
      className="live__bar"
      role="progressbar"
      aria-labelledby={labelledBy}
      aria-valuemin={0}
      aria-valuemax={bar.max}
      aria-valuenow={bar.value}
      aria-valuetext={`${formatCount(bar.value)} of ${formatCount(bar.max)} comments, ${bar.percent}%`}
    >
      <i style={{ width: `${(bar.value / bar.max) * 100}%` }} />
    </div>
  );
}
