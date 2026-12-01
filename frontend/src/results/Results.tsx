import { useEffect, useRef, useState } from 'react';
import type { AnalysisService } from '../api/service';
import { type AnalysisResult, PERIOD_IDS, type PeriodId, type PeriodSummary } from '../api/types';
import { FigureTile, type Tone } from '../components/FigureTile';
import { MoodBar } from '../components/MoodBar';
import { Panel } from '../components/Panel';
import { prefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import { formatPeriod } from '../lib/dates';
import { formatCount, formatPercent, sentimentShare } from '../lib/format';
import { MOODS, moodColor, moodLabel, moodOnColor } from '../lib/mood';
import { ChangeCards } from './ChangeCards';
import { notableChanges } from './changes';
import { EvidenceDrawer } from './EvidenceDrawer';
import { headline } from './headline';
import { MoodTrend } from './MoodTrend';
import type { EvidenceSelection } from './selection';
import './Results.css';

interface Props {
  result: AnalysisResult;
  service: AnalysisService;
  /** `YYYY-MM-DD`: dates in the current year are shown without the year. */
  today: string;
}

const isPartial = ({ periods, quotaLimited }: AnalysisResult) =>
  quotaLimited || PERIOD_IDS.some((p) => periods[p].videoCapHit || periods[p].commentCapHitVideos > 0);

/** The results, in the concept's order. Every number opens the comments behind it. */
export function Results({ result, service, today }: Props) {
  const [selection, setSelection] = useState<EvidenceSelection | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const { A, B } = result.periods;
  const isDemo = result.source !== 'youtube';
  const total = A.commentCount + B.commentCount;
  const videos = A.videoCount + B.videoCount;

  // A finished analysis: bring the headline into view and move focus to it.
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView?.({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
  }, []);

  return (
    <div className="res">
      <div className="head">
        <h2 ref={heading} tabIndex={-1}>
          {headline(result)}
        </h2>
        <p>
          {result.channel.handle ?? result.channel.title} · {formatPeriod(A.range, today)} vs {formatPeriod(B.range, today)} ·{' '}
          {formatCount(total)} comments from {formatCount(videos)} videos
        </p>
        {(isPartial(result) || isDemo) && (
          <div className="head__chips">
            {isPartial(result) && (
              <span className="chip" role="note" aria-label="Partial data notice">
                Partial data: video/comment limits or the daily quota were reached
              </span>
            )}
            {isDemo && (
              <span className="chip" role="note" aria-label="Demo data notice">
                Demo data: generated in your browser, not from YouTube
              </span>
            )}
          </div>
        )}
      </div>

      <Figures a={A} b={B} />

      <div className="grid2">
        <MoodTrend result={result} onSelect={setSelection} />
        <OverallMood result={result} today={today} onSelect={setSelection} />
      </div>

      <ChangeCards
        changes={notableChanges(result)}
        service={service}
        analysisKey={result.key}
        onSelect={setSelection}
      />

      <Topics result={result} onSelect={setSelection} />

      <p className="note">
        YouTube doesn't make dislike counts public, so the app uses likes on comments instead. No generative AI: every
        figure is a count of comments labeled {moodLabel('praise')}, {moodLabel('neutral')} or {moodLabel('criticism')}.
        Generated{' '}
        {new Date(result.generatedAt).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })}.
      </p>

      {selection && (
        <EvidenceDrawer
          key={JSON.stringify(selection)}
          selection={selection}
          service={service}
          analysisKey={result.key}
          isDemo={isDemo}
          onClose={() => setSelection(null)}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Figure tiles                                                        */
/* ------------------------------------------------------------------ */

/** Change in share, in points; its tone follows meaning (fewer complaints = good). */
function shareTile(a: PeriodSummary, b: PeriodSummary, mood: 'praise' | 'criticism') {
  const before = sentimentShare(a.sentiment, mood);
  const after = sentimentShare(b.sentiment, mood);
  if (before === null || after === null) return { value: formatPercent(after), detail: undefined, tone: 'flat' as Tone };
  const delta = Math.round((after - before) * 10) / 10;
  const better = mood === 'praise' ? delta > 0 : delta < 0;
  const sign = delta > 0 ? '+' : delta < 0 ? '−' : '±';
  return {
    value: formatPercent(after),
    detail: `${sign}${Math.abs(delta).toFixed(1)} pts from ${formatPercent(before)}`,
    tone: (delta === 0 ? 'flat' : better ? 'good' : 'bad') as Tone,
  };
}

const perComment = (p: PeriodSummary) => (p.commentCount > 0 ? p.likeCount / p.commentCount : null);

function Figures({ a, b }: { a: PeriodSummary; b: PeriodSummary }) {
  const praise = shareTile(a, b, 'praise');
  const criticism = shareTile(a, b, 'criticism');
  const likesA = perComment(a);
  const likesB = perComment(b);
  const likes =
    likesA === null || likesB === null
      ? { detail: undefined, tone: 'flat' as Tone }
      : likesB.toFixed(1) === likesA.toFixed(1)
        ? { detail: `same as ${likesA.toFixed(1)}`, tone: 'flat' as Tone }
        : { detail: `${likesB > likesA ? 'up' : 'down'} from ${likesA.toFixed(1)}`, tone: (likesB > likesA ? 'good' : 'bad') as Tone };

  return (
    <div className="figs">
      <FigureTile
        label="Comments analyzed"
        value={formatCount(a.commentCount + b.commentCount)}
        detail={`${formatCount(a.commentCount)} in A · ${formatCount(b.commentCount)} in B`}
      />
      <FigureTile label={moodLabel('praise')} value={praise.value} detail={praise.detail} tone={praise.tone} />
      <FigureTile label={moodLabel('criticism')} value={criticism.value} detail={criticism.detail} tone={criticism.tone} />
      <FigureTile
        label="Likes per comment"
        value={likesB === null ? '—' : likesB.toFixed(1)}
        detail={likes.detail}
        tone={likes.tone}
      />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Overall mood: one 100% bar per period (HTML), grown from 0          */
/* ------------------------------------------------------------------ */

function OverallMood({
  result,
  today,
  onSelect,
}: {
  result: AnalysisResult;
  today: string;
  onSelect: (selection: EvidenceSelection) => void;
}) {
  const [grown, setGrown] = useState(false);
  useEffect(() => {
    let second = 0;
    const first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => setGrown(true));
    });
    return () => {
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
    };
  }, []);

  return (
    <Panel title="Overall mood" description="Every comment in each period">
      <div className="mood">
        {PERIOD_IDS.map((period) => {
          const summary = result.periods[period];
          return (
            <div key={period}>
              <div className="lab">
                <b>
                  Period {period} · {formatPeriod(summary.range, today)}
                </b>
                <span>{formatCount(summary.commentCount)} comments</span>
              </div>
              <div className="stackbar" role="group" aria-label={`Period ${period} mood`}>
                {MOODS.map((mood) => {
                  const count = summary.sentiment[mood];
                  const width = sentimentShare(summary.sentiment, mood) ?? 0;
                  if (count === 0) return null;
                  return (
                    <button
                      key={mood}
                      type="button"
                      style={{ flexBasis: grown ? `${width.toFixed(1)}%` : 0, background: moodColor(mood), color: moodOnColor(mood) }}
                      aria-label={`Period ${period}: ${moodLabel(mood)} ${Math.round(width)}%, ${formatCount(count)} comments`}
                      onClick={() => onSelect({ kind: 'sentiment', period, sentiment: mood })}
                    >
                      {width >= 7 ? `${Math.round(width)}%` : ''}
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
      <div className="key" aria-hidden="true">
        {MOODS.map((mood) => (
          <span key={mood}>
            <i style={{ background: moodColor(mood) }} />
            {moodLabel(mood)}
          </span>
        ))}
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------------------ */
/* What people talk about                                              */
/* ------------------------------------------------------------------ */

function Topics({ result, onSelect }: { result: AnalysisResult; onSelect: (selection: EvidenceSelection) => void }) {
  // One scale for both periods, so bar lengths compare across the columns.
  const max = Math.max(1, ...PERIOD_IDS.flatMap((p) => result.keywords[p].map((k) => k.count)));
  return (
    <Panel
      title="What people talk about"
      description="Comments mentioning each word, coloured by mood. Click one to read them."
    >
      <div className="kws">
        {PERIOD_IDS.map((period: PeriodId) => (
          <div key={period}>
            <h4 id={`kws-${period}`}>Period {period}</h4>
            {result.keywords[period].length === 0 ? (
              <p className="kws__empty">No keywords: this period has no analyzed comments.</p>
            ) : (
              <ol className="kws__list" aria-labelledby={`kws-${period}`}>
                {result.keywords[period].map((keyword) => (
                  <li key={keyword.term}>
                    <button
                      type="button"
                      className="kw"
                      aria-label={
                        // Starts with the visible text ("audio 175") so voice control can target it.
                        `${keyword.term} ${formatCount(keyword.count)} comments in period ${period}: ` +
                        MOODS.map((m) => `${formatPercent(sentimentShare(keyword.sentiment, m), 0)} ${moodLabel(m)}`).join(', ')
                      }
                      onClick={() => onSelect({ kind: 'keyword', period, term: keyword.term })}
                    >
                      <span>{keyword.term}</span>{' '}
                      <MoodBar counts={keyword.sentiment} scale={keyword.count / max} />{' '}
                      <span className="n">{formatCount(keyword.count)}</span>
                    </button>
                  </li>
                ))}
              </ol>
            )}
          </div>
        ))}
      </div>
    </Panel>
  );
}
