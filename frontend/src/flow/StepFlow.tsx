import { type ReactNode, type Ref, useEffect, useImperativeHandle, useRef, useState } from 'react';
import type { AnalysisService } from '../api/service';
import type { AnalysisRequest, DateRange, VideoRequest, VideoSummary } from '../api/types';
import { prefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import { type VideoListState, useVideoList } from '../hooks/useVideoList';
import { formatDay, formatPeriod, periodPresets, presetRanges } from '../lib/dates';
import { formatResetTime } from '../lib/format';
import { EARLIEST_DATE, type FieldKey, parseChannelInput, validateAnalysisForm } from '../lib/validation';
import { CHANNEL_INPUT_ID, STEP_LABELS } from './stepIds';
import './Steps.css';

const STEP_COUNT = STEP_LABELS.length;
/** Focus moves to the next step once the previous one has collapsed (the concept's 0.35s). */
const FOCUS_DELAY_MS = 350;
/** Demo thumbnails: the concept's tile colours. */
const THUMB_HUES = ['#e8505b', '#4a7cf3', '#f29d38', '#2ea37a', '#9b5de5', '#3aa6b9'];
const EMPTY = new Set<string>();

type Field = FieldKey | 'videos';
const PERIOD_FIELDS: Record<1 | 2, readonly FieldKey[]> = {
  1: ['periodA.start', 'periodA.end', 'periodA'],
  2: ['periodB.start', 'periodB.end', 'periodB'],
};
const FIELD_ID: Record<FieldKey, string> = {
  channel: CHANNEL_INPUT_ID,
  'periodA.start': 'periodA-start',
  'periodA.end': 'periodA-end',
  periodA: 'periodA-start',
  'periodB.start': 'periodB-start',
  'periodB.end': 'periodB-end',
  periodB: 'periodB-start',
};

export interface StepFlowHandle {
  /** "New analysis": back to step 1, inputs kept. */
  reset(): void;
  /** Reopen a step, optionally with a message under it (e.g. an error from the analysis). */
  reopen(step: number, message?: string): void;
}

interface StepFlowProps {
  service: AnalysisService;
  /** `YYYY-MM-DD` in the viewer's time zone. */
  today: string;
  /** Shortcut chips under step 1; pass only while using demo data. */
  demoChannels?: readonly string[];
  onAnalyze: (request: AnalysisRequest) => void;
  /** A step was reopened: the current analysis (and its results) no longer apply. */
  onReopen: () => void;
  ref?: Ref<StepFlowHandle>;
}

const replaceAt = <T,>(items: readonly T[], index: number, value: T): T[] =>
  items.map((item, i) => (i === index ? value : item));

export function StepFlow({ service, today, demoChannels = [], onAnalyze, onReopen, ref }: StepFlowProps) {
  const [channel, setChannel] = useState('');
  const [periods, setPeriods] = useState(() => presetRanges(90, today));
  const [revealed, setRevealed] = useState(0);
  const [done, setDone] = useState<boolean[]>(() => Array(STEP_COUNT).fill(false));
  const [errors, setErrors] = useState<(string | null)[]>(() => Array(STEP_COUNT).fill(null));
  const [invalid, setInvalid] = useState<Field | null>(null);
  const [excluded, setExcluded] = useState<{ key: string | null; ids: Set<string> }>({ key: null, ids: EMPTY });
  const steps = useRef<(HTMLElement | null)[]>([]);
  const focusTimer = useRef(0);

  const parsed = parseChannelInput(channel);
  const videoRequest: VideoRequest | null =
    parsed.ok && revealed >= 3 && done[0] && done[1] && done[2]
      ? { channel: parsed.channel.value, ...periods }
      : null;
  const { state: videos, retry } = useVideoList(service, videoRequest);
  const list = videos.status === 'success' ? videos.videos : [];
  const excludedIds = videos.status === 'success' && excluded.key === videos.key ? excluded.ids : EMPTY;
  const selected = list.filter((v) => !excludedIds.has(v.id));

  // The video list can show the channel is wrong: then step 1 is open, with that message.
  const channelRejected = videos.status === 'error' && videos.error.code === 'INVALID_CHANNEL';
  const isDone = (step: number) => done[step] === true && !(step === 0 && channelRejected);
  const errorFor = (step: number) =>
    errors[step] ?? (step === 0 && channelRejected && videos.status === 'error' ? videos.error.message : null);

  useEffect(() => {
    if (channelRejected) document.getElementById(CHANNEL_INPUT_ID)?.focus();
  }, [channelRejected]);
  useEffect(() => () => window.clearTimeout(focusTimer.current), []);

  const focusStepSoon = (step: number) => {
    window.clearTimeout(focusTimer.current);
    focusTimer.current = window.setTimeout(
      () => {
        const section = steps.current[step];
        const target = section?.querySelector<HTMLElement>('input') ?? section?.querySelector<HTMLElement>('h2');
        // Not into a collapsed (inert) step: browsers refuse that anyway, and the flow has moved on.
        if (target && !target.closest('[inert]')) target.focus({ preventScroll: true });
      },
      prefersReducedMotion() ? 0 : FOCUS_DELAY_MS,
    );
  };

  const reopen = (step: number, message?: string) => {
    setDone((d) => replaceAt(d, step, false));
    setErrors((e) => replaceAt(e, step, message ?? null));
    onReopen();
    focusStepSoon(step);
  };

  useImperativeHandle(ref, () => ({
    reset() {
      setRevealed(0);
      setDone(Array(STEP_COUNT).fill(false));
      setErrors(Array(STEP_COUNT).fill(null));
      setInvalid(null);
      window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
      focusStepSoon(0);
    },
    reopen,
  }));

  function problem(step: number): { message: string; field: Field } | null {
    if (step === 0) return parsed.ok ? null : { message: parsed.error, field: 'channel' };
    if (step === 1 || step === 2) {
      const formErrors = validateAnalysisForm({ channel, ...periods }, today);
      const field = PERIOD_FIELDS[step].find((key) => formErrors[key]);
      return field ? { message: formErrors[field]!, field } : null;
    }
    if (videos.status !== 'success') return { message: 'Wait for the video list first.', field: 'videos' };
    return selected.length === 0 ? { message: 'Pick at least one video.', field: 'videos' } : null;
  }

  function next(step: number) {
    const found = problem(step);
    setErrors((e) => replaceAt(e, step, found?.message ?? null));
    setInvalid(found?.field ?? null);
    if (found) {
      const id = found.field === 'videos' ? (list[0] ? `video-${list[0].id}` : null) : FIELD_ID[found.field];
      if (id) document.getElementById(id)?.focus();
      return;
    }
    setDone((d) => replaceAt(d, step, true));
    if (step < STEP_COUNT - 1) {
      setRevealed((r) => Math.max(r, step + 1));
      if (!done[step + 1]) focusStepSoon(step + 1);
      return;
    }
    // The analysis starts and the results take focus: a step focus still pending must not pull it back.
    window.clearTimeout(focusTimer.current);
    if (parsed.ok) {
      onAnalyze({
        channel: parsed.channel.value,
        ...periods,
        groupBy: 'videoPublishedAt',
        excludedVideoIds: list.filter((v) => excludedIds.has(v.id)).map((v) => v.id),
      });
    }
  }

  const toggleVideo = (id: string) => {
    if (videos.status !== 'success') return;
    setExcluded((prev) => {
      const ids = new Set(prev.key === videos.key ? prev.ids : EMPTY);
      if (ids.has(id)) ids.delete(id);
      else ids.add(id);
      return { key: videos.key, ids };
    });
  };

  const setPeriod = (key: 'periodA' | 'periodB', range: DateRange) => setPeriods((p) => ({ ...p, [key]: range }));
  const summaries = [
    parsed.ok ? parsed.channel.value : channel.trim(),
    formatPeriod(periods.periodA, today),
    formatPeriod(periods.periodB, today),
    `${selected.length} of ${list.length} videos`,
  ];
  const invalidIf = (field: Field) => (invalid === field ? true : undefined);

  const card = (step: number, title: string, hint: string, body: ReactNode, after?: ReactNode) => (
    <StepCard
      key={step}
      label={STEP_LABELS[step]!}
      title={title}
      hint={hint}
      done={isDone(step)}
      summary={summaries[step]!}
      error={errorFor(step)}
      errorId={`step-${step}-error`}
      onEdit={() => reopen(step)}
      onSubmit={() => next(step)}
      sectionRef={(element) => {
        steps.current[step] = element;
      }}
      after={after}
    >
      {body}
    </StepCard>
  );

  const periodStep = (step: 1 | 2, key: 'periodA' | 'periodB', title: string, hint: string) => {
    const range = periods[key];
    const errorId = `step-${step}-error`;
    return card(
      step,
      title,
      hint,
      <>
        <div className="chips">
          {periodPresets(key === 'periodA' ? 'A' : 'B', today).map((preset) => (
            <button key={preset.id} type="button" className="chip" onClick={() => setPeriod(key, preset.range)}>
              {preset.label}
            </button>
          ))}
        </div>
        <div className="row">
          <label>
            From
            <input
              id={`${key}-start`}
              type="date"
              value={range.start}
              min={EARLIEST_DATE}
              max={today}
              aria-invalid={invalidIf(`${key}.start`) ?? invalidIf(key)}
              aria-describedby={errorId}
              onChange={(e) => setPeriod(key, { ...range, start: e.target.value })}
            />
          </label>
          <label>
            To
            <input
              id={`${key}-end`}
              type="date"
              value={range.end}
              min={EARLIEST_DATE}
              max={today}
              aria-invalid={invalidIf(`${key}.end`)}
              aria-describedby={errorId}
              onChange={(e) => setPeriod(key, { ...range, end: e.target.value })}
            />
          </label>
          <button type="submit" className="btn next">
            Next
          </button>
        </div>
      </>,
    );
  };

  return (
    <div className="col">
      {card(
        0,
        'Who do you want to analyze?',
        'Paste a channel link, an @handle or a channel ID.',
        <div className="row">
          <div className="grow">
            <input
              id={CHANNEL_INPUT_ID}
              type="text"
              aria-label="Channel"
              placeholder="@creatorlab"
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              value={channel}
              aria-invalid={invalidIf('channel') ?? (channelRejected || undefined)}
              aria-describedby="step-0-error"
              onChange={(e) => setChannel(e.target.value)}
            />
          </div>
          <button type="submit" className="btn next">
            Next
          </button>
        </div>,
        demoChannels.length > 0 && (
          <div className="chips demo-channels" role="group" aria-label="Demo channels">
            <span>Try a demo channel:</span>
            {demoChannels.map((demo) => (
              <button key={demo} type="button" className="chip" onClick={() => setChannel(demo)}>
                {demo}
              </button>
            ))}
          </div>
        ),
      )}
      {revealed >= 1 && periodStep(1, 'periodA', 'First period', 'Videos published in this range form period A.')}
      {revealed >= 2 &&
        periodStep(2, 'periodB', 'Second period', 'Compare it with a later range, for example the last three months.')}
      {revealed >= 3 &&
        card(
          3,
          'Which videos?',
          'All videos in both periods are selected. Untick any you want to leave out.',
          <>
            <VideoList
              state={videos}
              excluded={excludedIds}
              today={today}
              onToggle={toggleVideo}
              onRetry={retry}
              invalid={invalid === 'videos'}
            />
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button type="submit" className="btn next">
                Analyze comments
              </button>
            </div>
          </>,
        )}
    </div>
  );
}

interface StepCardProps {
  label: string;
  title: string;
  hint: string;
  done: boolean;
  summary: string;
  error: string | null;
  errorId: string;
  onEdit: () => void;
  onSubmit: () => void;
  sectionRef: (element: HTMLElement | null) => void;
  children: ReactNode;
  after?: ReactNode;
}

/** One step: the open card, or (once done) a summary row with Edit. */
function StepCard({ label, title, hint, done, summary, error, errorId, onEdit, onSubmit, sectionRef, children, after }: StepCardProps) {
  return (
    <section ref={sectionRef} className={done ? 'step done' : 'step'} aria-label={label}>
      <div className="sum">
        <span className="k">{label}</span>
        <span className="v">{summary}</span>
        {/* The visible "Edit" starts the spoken name, which says what is edited. */}
        <button type="button" className="edit" aria-label={`Edit ${label.toLowerCase()}`} onClick={onEdit}>
          Edit
        </button>
      </div>
      {/* inert while collapsed: the hidden inputs stay out of the tab order */}
      <div className="body" inert={done}>
        <div className="inner">
          <div className="pad">
            <h2 tabIndex={-1}>{title}</h2>
            <p className="hint">{hint}</p>
            <form
              noValidate
              onSubmit={(event) => {
                event.preventDefault();
                onSubmit();
              }}
            >
              {children}
            </form>
            <p id={errorId} className="err" aria-live="polite">
              {error}
            </p>
            {after}
          </div>
        </div>
      </div>
    </section>
  );
}

interface VideoListProps {
  state: VideoListState;
  excluded: ReadonlySet<string>;
  today: string;
  onToggle: (id: string) => void;
  onRetry: () => void;
  invalid: boolean;
}

function VideoList({ state, excluded, today, onToggle, onRetry, invalid }: VideoListProps) {
  if (state.status === 'idle' || state.status === 'loading') {
    return (
      <p className="vids-note" role="status">
        Finding the videos in both periods…
      </p>
    );
  }
  if (state.status === 'error') {
    const { error } = state;
    if (error.code === 'INVALID_CHANNEL') return <p className="vids-note">Check the channel above.</p>;
    if (error.code === 'QUOTA_EXHAUSTED') {
      return (
        <p className="vids-note" role="alert">
          The daily YouTube quota has been used up, so the videos can't be listed right now.
          {error.retryAt && ` It resets at midnight Pacific time (${formatResetTime(error.retryAt)}).`}
        </p>
      );
    }
    return (
      <p className="vids-note" role="alert">
        {error.code === 'NETWORK' ? "Can't reach the analysis service." : error.message}
        <button type="button" className="ghost" onClick={onRetry}>
          Try again
        </button>
      </p>
    );
  }
  if (state.videos.length === 0) {
    return <p className="vids-note">No videos were published in these periods. Try wider dates.</p>;
  }
  return (
    <ul className="vids" aria-label="Videos">
      {state.videos.map((video, i) => (
        <VideoRow
          key={video.id}
          video={video}
          index={i}
          checked={!excluded.has(video.id)}
          today={today}
          invalid={invalid}
          onToggle={() => onToggle(video.id)}
        />
      ))}
    </ul>
  );
}

function VideoRow({
  video,
  index,
  checked,
  today,
  invalid,
  onToggle,
}: {
  video: VideoSummary;
  index: number;
  checked: boolean;
  today: string;
  invalid: boolean;
  onToggle: () => void;
}) {
  return (
    <li>
      <label>
        <input
          id={`video-${video.id}`}
          type="checkbox"
          checked={checked}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? 'step-3-error' : undefined}
          onChange={onToggle}
        />
        {video.thumbnailUrl ? (
          <img className="thumb" src={video.thumbnailUrl} alt="" width={64} height={36} loading="lazy" referrerPolicy="no-referrer" />
        ) : (
          // Demo videos are made up: a coloured tile with the period letter, as in the concept.
          <span className="thumb" style={{ background: THUMB_HUES[index % THUMB_HUES.length] }} aria-hidden="true">
            {video.period}
          </span>
        )}
        <span className="t">
          <span className="visually-hidden">Period {video.period}: </span>
          {video.title}
        </span>
        {video.thumbnailUrl && (
          <span className="tag" aria-hidden="true">
            {video.period}
          </span>
        )}
        <small>{formatDay(video.publishedAt, today)}</small>
      </label>
    </li>
  );
}
