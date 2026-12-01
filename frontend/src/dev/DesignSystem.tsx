/**
 * DEV ONLY: every shared piece on one page, for visual checks.
 * Open http://localhost:5173/#design-system while `npm run dev` runs.
 * main.tsx loads it only when import.meta.env.DEV, so it never ships.
 */
import { useState } from 'react';
import { BrandMark } from '../components/Brand';
import { FigureTile } from '../components/FigureTile';
import { MoodBar } from '../components/MoodBar';
import { DemoChip, MoodPill } from '../components/MoodPill';
import { Panel } from '../components/Panel';
import { SegmentedControl } from '../components/SegmentedControl';
import { MOODS, moodColor, moodLabel } from '../lib/mood';
import './DesignSystem.css';

type Theme = 'system' | 'light' | 'dark';

export function DesignSystem() {
  const [theme, setTheme] = useState<Theme>('system');
  const [mood, setMood] = useState<'all' | 'praise' | 'neutral' | 'criticism'>('all');
  const applyTheme = (next: Theme) => {
    setTheme(next);
    if (next === 'system') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', next);
  };

  return (
    <>
      <div className="bar">
        <BrandMark />
        <b>Aggregator</b>
        <DemoChip />
        <button type="button" className="ghost">
          New analysis
        </button>
      </div>
      <main className="ds">
        <h1 className="ds__title">Design system</h1>
        <SegmentedControl
          label="Theme"
          hideLabel={false}
          options={[
            { value: 'system', label: 'System' },
            { value: 'light', label: 'Light' },
            { value: 'dark', label: 'Dark' },
          ]}
          value={theme}
          onChange={applyTheme}
        />

        <h2 className="ds__h">Type</h2>
        <p className="ds__brand">Aggregator</p>
        <p className="ds__how">Read a whole channel's comments in a minute</p>
        <p className="ds__step">Who do you want to analyze?</p>
        <p>Body 16px / 1.55. Pick a channel and two periods.</p>
        <p className="muted">Muted 16px. Only public comments are used.</p>

        <h2 className="ds__h">Buttons and chips</h2>
        <div className="ds__row">
          <button type="button" className="btn btn--cta">
            Start analyzing
          </button>
          <button type="button" className="btn">
            Next
          </button>
          <button type="button" className="btn" disabled>
            Disabled
          </button>
          <button type="button" className="ghost">
            New analysis
          </button>
        </div>
        <div className="chips">
          <button type="button" className="chip">
            Last summer (Jun–Aug)
          </button>
          <button type="button" className="chip">
            Jan to Mar
          </button>
          <button type="button" className="chip" aria-pressed="true">
            Pressed chip
          </button>
        </div>
        <SegmentedControl
          label="Mood filter"
          options={[{ value: 'all', label: 'All' }, ...MOODS.map((m) => ({ value: m, label: moodLabel(m) }))]}
          value={mood}
          onChange={setMood}
        />

        <h2 className="ds__h">Mood</h2>
        <div className="ds__row">
          {MOODS.map((m) => (
            <MoodPill key={m} sentiment={m} />
          ))}
          <span className="tag">A</span>
          <span className="tag">B</span>
        </div>
        <div className="ds__bars">
          <MoodBar counts={{ praise: 90, neutral: 40, criticism: 45 }} />
          <MoodBar counts={{ praise: 172, neutral: 22, criticism: 16 }} scale={0.6} />
        </div>
        <div className="key">
          {MOODS.map((m) => (
            <span key={m}>
              <i style={{ background: moodColor(m) }} />
              {moodLabel(m)}
            </span>
          ))}
        </div>

        <h2 className="ds__h">Figure tiles</h2>
        <div className="ds__figs">
          <FigureTile label="Comments analyzed" value="6,602" detail="3,122 in A · 3,480 in B" />
          <FigureTile label="Loved it" value="61.1%" detail="+9.5 pts from 51.6%" tone="good" />
          <FigureTile label="Not a fan" value="15.3%" detail="−6.0 pts from 21.3%" tone="good" />
          <FigureTile label="Likes per comment" value="6.3" detail="up from 4.1" tone="good" />
        </div>

        <h2 className="ds__h">Card and panel</h2>
        <div className="card ds__card">
          <p className="ds__step">First period</p>
          <p className="muted">Videos published in this range form period A.</p>
        </div>
        <Panel title="Overall mood" description="Every comment in each period">
          <p>Panel content.</p>
        </Panel>
      </main>
    </>
  );
}
