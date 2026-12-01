import { type CSSProperties, useRef, useState } from 'react';
import { RisingLine } from '../components/Brand';
import { prefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import './Landing.css';

/** The seven drips that fall into the logo (concept values). */
const DROPS: ReadonlyArray<{ x: string; y: string; s: string; d: string }> = [
  { x: '-34vw', y: '-28svh', s: '46px', d: '1.25s' },
  { x: '31vw', y: '-30svh', s: '34px', d: '1.35s' },
  { x: '38vw', y: '8svh', s: '56px', d: '1.2s' },
  { x: '-40vw', y: '14svh', s: '40px', d: '1.4s' },
  { x: '-14vw', y: '34svh', s: '30px', d: '1.5s' },
  { x: '18vw', y: '33svh', s: '44px', d: '1.3s' },
  { x: '4vw', y: '-36svh', s: '26px', d: '1.45s' },
];

/** Where the demo's fine print sends people who want to analyze a real channel. */
const QUICK_START_URL = 'https://github.com/callmeUmar/YoutubeAggregation#quick-start-docker';

/** How long the landing fades and scales down before the app appears. */
export const LEAVE_MS = 450;

interface LandingProps {
  /** Play the intro (melt, drips, flash). False for reduced motion or a return visit. */
  intro: boolean;
  /** Called once the leave transition has finished. */
  onStart: () => void;
  /** The app runs on sample data (no backend, e.g. the GitHub Pages demo): say so in the fine print. */
  demo?: boolean;
}

export function Landing({ intro, onStart, demo = false }: LandingProps) {
  const [leaving, setLeaving] = useState(false);
  // The cue is invisible until its fade starts (4.7s): keep it out of the tab order until then.
  const [cueShown, setCueShown] = useState(false);
  const cueFocusable = !intro || cueShown;
  const howRef = useRef<HTMLElement>(null);

  const start = () => {
    if (leaving) return;
    setLeaving(true);
    window.setTimeout(onStart, prefersReducedMotion() ? 0 : LEAVE_MS);
  };

  const scrollToHow = () =>
    howRef.current?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth' });

  return (
    <main className={leaving ? 'landing leaving' : 'landing'}>
      <section className={intro ? 'hero' : 'hero hero--still'} aria-label="Intro">
        {intro && (
          <div aria-hidden="true">
            {DROPS.map((drop) => (
              <i
                key={`${drop.x}${drop.y}`}
                className="drop"
                style={{ '--x': drop.x, '--y': drop.y, '--s': drop.s, '--d': drop.d } as CSSProperties}
              />
            ))}
          </div>
        )}
        <div className="slime" aria-hidden="true" />
        <RisingLine className="mark" />
        <div className="wordmark">
          <h1>Aggregator</h1>
          <p>Comment insights for YouTube channels</p>
        </div>
        <button
          type="button"
          className="cue"
          aria-label="Scroll down"
          tabIndex={cueFocusable ? undefined : -1}
          onClick={scrollToHow}
          onAnimationStart={(event) => {
            if (event.target === event.currentTarget && event.animationName === 'fade') setCueShown(true);
          }}
        >
          Scroll down
          <svg width="16" height="40" viewBox="0 0 16 40" aria-hidden="true" focusable="false">
            <path d="M8 2v34M2 30l6 7 6-7" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
        </button>
      </section>

      <section ref={howRef} className="band" id="how" aria-labelledby="how-title">
        <div className="how">
          <h2 id="how-title">Read a whole channel's comments in a minute</h2>
          <p>
            No more scrolling video by video. Pick a channel and two periods, and see how viewers' mood and talking
            points changed, with the real comments behind every number.
          </p>
          <div className="steps3">
            <div className="s3">
              <svg viewBox="0 0 56 56" aria-hidden="true" focusable="false">
                <rect x="4" y="8" width="48" height="34" rx="12" fill="var(--red)" />
                <path d="M14 42l-4 10 14-10z" fill="var(--red)" />
                <text
                  x="28"
                  y="31"
                  textAnchor="middle"
                  fill="#fff"
                  style={{ stroke: 'none', font: '900 20px Roboto,system-ui,sans-serif' }}
                >
                  @
                </text>
              </svg>
              <h3>Pick a channel</h3>
              <p>
                Paste a channel link, an @handle like @creatorlab, or a channel ID. Any public channel works, not just
                your own, so you can check a competitor too.
              </p>
            </div>
            <div className="s3">
              <svg viewBox="0 0 56 56" aria-hidden="true" focusable="false">
                <rect x="6" y="10" width="44" height="40" rx="9" fill="none" stroke="var(--ink)" strokeWidth="3" />
                <rect x="6" y="10" width="44" height="12" rx="6" fill="var(--red)" />
                <rect x="13" y="28" width="12" height="8" rx="2" fill="var(--good)" />
                <rect x="31" y="28" width="12" height="8" rx="2" fill="var(--meh)" />
              </svg>
              <h3>Choose two periods</h3>
              <p>
                Set a date range for period A and one for period B, for example summer vs. the last three months.
                Videos published in each range are grouped together, and you can untick any video you want to leave
                out.
              </p>
            </div>
            <div className="s3">
              <svg viewBox="0 0 56 56" aria-hidden="true" focusable="false">
                <rect x="6" y="30" width="10" height="20" rx="3" fill="var(--meh)" />
                <rect x="22" y="20" width="10" height="30" rx="3" fill="var(--good)" />
                <rect x="38" y="8" width="10" height="42" rx="3" fill="var(--red)" />
              </svg>
              <h3>See what changed</h3>
              <p>
                Every comment and reply is labeled Loved it, Meh or Not a fan. You get the mood week by week, the words
                people use most, and what rose or fell. Click any number to read the comments behind it.
              </p>
            </div>
          </div>
          <p className="fine">
            A typical channel takes about a minute, and results are saved, so opening the same channel again is
            instant. Only public comments are read; if a channel has comments turned off, you get a clear message
            instead of empty charts.
          </p>
          {demo && (
            <p className="fine">
              This demo uses sample data. <a href={QUICK_START_URL}>Run it locally with Docker</a> to analyze a real
              channel.
            </p>
          )}
          <div className="go">
            <button type="button" className="btn btn--cta" onClick={start}>
              Start analyzing
            </button>
            <small>Only public comments are used</small>
          </div>
        </div>
      </section>
    </main>
  );
}
