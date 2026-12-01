import { useEffect, useRef, useState } from 'react';
import {
  CartesianGrid,
  type DotItemDotProps,
  Line,
  LineChart,
  ReferenceArea,
  Tooltip,
  type TooltipContentProps,
  XAxis,
  YAxis,
} from 'recharts';
import type { AnalysisResult, PeriodId, TrendBucket } from '../api/types';
import { Panel } from '../components/Panel';
import { usePrefersReducedMotion } from '../hooks/usePrefersReducedMotion';
import { formatRange } from '../lib/dates';
import { formatCount, share } from '../lib/format';
import { moodLabel } from '../lib/mood';
import { type EvidenceSelection, bucketLabel } from './selection';

type Series = 'praiseA' | 'criticismA' | 'praiseB' | 'criticismB';

interface Row {
  x: number;
  bucket?: TrendBucket;
  praiseA?: number | null;
  criticismA?: number | null;
  praiseB?: number | null;
  criticismB?: number | null;
}

const pct = (b: TrendBucket, mood: 'praise' | 'criticism') => share(b.sentiment[mood], b.commentCount);
const SMALL = 520; // the concept's narrow-chart breakpoint: shorter end labels, no week labels

/** Period A's buckets, a gap, then period B's, along one x axis (concept: A then B). */
function buildRows(trend: readonly TrendBucket[]) {
  const ofPeriod = (p: PeriodId) => trend.filter((b) => b.period === p).sort((x, y) => x.index - y.index);
  const a = ofPeriod('A');
  const b = ofPeriod('B');
  const offset = a.length + 1;
  const rows: Row[] = [
    ...a.map((bucket) => ({ x: bucket.index, bucket, praiseA: pct(bucket, 'praise'), criticismA: pct(bucket, 'criticism') })),
    { x: a.length },
    ...b.map((bucket) => ({
      x: offset + bucket.index,
      bucket,
      praiseB: pct(bucket, 'praise'),
      criticismB: pct(bucket, 'criticism'),
    })),
  ];
  return { rows, a, b, offset, last: offset + Math.max(b.length - 1, 0) };
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry?.contentRect.width ?? 0));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

interface Props {
  result: AnalysisResult;
  onSelect: (selection: EvidenceSelection) => void;
}

export function MoodTrend({ result, onSelect }: Props) {
  const reducedMotion = usePrefersReducedMotion();
  const [figure, width] = useWidth<HTMLDivElement>();
  const [showTable, setShowTable] = useState(false);
  const { rows, a, b, offset, last } = buildRows(result.trend);
  const small = width > 0 && width < SMALL;
  const values = rows.flatMap((r) => [r.praiseA, r.criticismA, r.praiseB, r.criticismB]).filter((v): v is number => v != null);
  const yMax = values.some((v) => v > 80) ? 100 : 80;
  const unit = result.granularity === 'week' ? 'week' : '30-day block';
  const select = (bucket: TrendBucket) => {
    if (bucket.commentCount > 0) onSelect({ kind: 'bucket', period: bucket.period, bucket, granularity: result.granularity });
  };

  const lastB = b[b.length - 1];
  const endLabel = (series: Series) =>
    function EndLabel(props: { x?: number | string; y?: number | string; index?: number; value?: unknown }) {
      if (props.index !== rows.length - 1 || typeof props.value !== 'number') return null;
      const mood = series.startsWith('praise') ? 'praise' : 'criticism';
      return (
        <text
          x={Number(props.x) + 8}
          y={Number(props.y) + 4}
          fill={mood === 'praise' ? 'var(--good-text)' : 'var(--bad-text)'}
          fontWeight={700}
        >
          {small ? '' : `${moodLabel(mood)} `}
          {Math.round(props.value)}%
        </text>
      );
    };

  const hitDot = (series: Series) =>
    function HitDot({ cx, cy, index }: DotItemDotProps) {
      const bucket = rows[index]?.bucket;
      if (cx == null || cy == null || !bucket || rows[index]?.[series] == null) return <g key={`${series}-${index}`} />;
      return (
        <circle
          key={`${series}-${index}`}
          className="trend-hit"
          cx={cx}
          cy={cy}
          r={10}
          fill="transparent"
          onClick={() => select(bucket)}
        />
      );
    };

  const line = (series: Series) => (
    <Line
      key={series}
      type="linear"
      dataKey={series}
      stroke={series.startsWith('praise') ? 'var(--good)' : 'var(--bad)'}
      strokeWidth={3}
      strokeLinejoin="round"
      strokeLinecap="round"
      dot={hitDot(series)}
      activeDot={{ r: 5, strokeWidth: 0 }}
      connectNulls={false}
      isAnimationActive={!reducedMotion}
      label={series.endsWith('B') ? endLabel(series) : undefined}
    />
  );

  const first = (s: 'praise' | 'criticism') => (a[0] ? pct(a[0], s) : null);
  const final = (s: 'praise' | 'criticism') => (lastB ? pct(lastB, s) : null);
  const describe = (s: 'praise' | 'criticism') =>
    `${moodLabel(s)} ${first(s) === null ? '' : `goes from ${Math.round(first(s)!)}%`}${final(s) === null ? '' : ` to ${Math.round(final(s)!)}%`}`;

  return (
    <Panel
      title="Mood week by week"
      description={`Share of comments that loved it or weren't a fan, by ${unit} of video release`}
    >
      <div ref={figure} className="fig">
        <p className="visually-hidden">
          {describe('praise')}; {describe('criticism')}. Use “View as table” below to read each {unit}.
        </p>
        <LineChart
          responsive
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
          data={rows}
          margin={{ top: 24, right: small ? 66 : 96, bottom: 4, left: 0 }}
          accessibilityLayer
        >
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <ReferenceArea
            x1={-0.4}
            x2={Math.max(a.length - 1, 0) + 0.4}
            fill="var(--chip)"
            fillOpacity={0.6}
            radius={8}
            ifOverflow="visible"
            label={{ value: 'Period A', position: 'insideTopLeft', fill: 'var(--mute)' }}
          />
          <ReferenceArea
            x1={offset - 0.4}
            x2={last + 0.4}
            fill="var(--chip)"
            fillOpacity={0.6}
            radius={8}
            ifOverflow="visible"
            label={{ value: 'Period B', position: 'insideTopLeft', fill: 'var(--mute)' }}
          />
          <XAxis
            type="number"
            dataKey="x"
            domain={[-0.5, last + 0.5]}
            ticks={[0, last]}
            tickFormatter={(v: number) =>
              small ? '' : bucketLabel(result.granularity, v === 0 ? 0 : Math.max(b.length - 1, 0))
            }
            axisLine={false}
            tickLine={false}
            tick={{ fill: 'var(--mute)' }}
          />
          <YAxis
            domain={[0, yMax]}
            ticks={yMax === 100 ? [0, 20, 40, 60, 80, 100] : [0, 20, 40, 60, 80]}
            tickFormatter={(v: number) => `${v}%`}
            axisLine={false}
            tickLine={false}
            tick={{ fill: 'var(--mute)' }}
            width={44}
          />
          <Tooltip cursor={{ stroke: 'var(--line)' }} content={(props) => <TrendTooltip {...props} granularity={result.granularity} />} />
          {line('praiseA')}
          {line('criticismA')}
          {line('praiseB')}
          {line('criticismB')}
        </LineChart>
      </div>

      <button type="button" className="quiet-link" aria-expanded={showTable} onClick={() => setShowTable((v) => !v)}>
        {showTable ? 'Hide table' : 'View as table'}
      </button>
      {showTable && (
        <div className="table-scroll">
          <table className="data-table">
            <caption className="visually-hidden">
              {moodLabel('praise')} and {moodLabel('criticism')} per {unit} of video release
            </caption>
            <thead>
              <tr>
                <th scope="col">{result.granularity === 'week' ? 'Week' : 'Block'}</th>
                <th scope="col">Videos published</th>
                <th scope="col">{moodLabel('praise')}</th>
                <th scope="col">{moodLabel('criticism')}</th>
                <th scope="col">Comments</th>
              </tr>
            </thead>
            <tbody>
              {[...a, ...b].map((bucket) => {
                const label = `${bucketLabel(result.granularity, bucket.index)} of ${bucket.period}`;
                const p = pct(bucket, 'praise');
                const c = pct(bucket, 'criticism');
                return (
                  <tr key={`${bucket.period}-${bucket.index}`}>
                    <th scope="row">{label}</th>
                    <td>{formatRange(bucket)}</td>
                    <td className="tabular">{p === null ? '—' : `${Math.round(p)}%`}</td>
                    <td className="tabular">{c === null ? '—' : `${Math.round(c)}%`}</td>
                    <td>
                      <button
                        type="button"
                        className="quiet-link"
                        disabled={bucket.commentCount === 0}
                        aria-label={`Read the ${formatCount(bucket.commentCount)} comments of ${label}`}
                        onClick={() => select(bucket)}
                      >
                        {formatCount(bucket.commentCount)}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function TrendTooltip({ active, payload, granularity }: TooltipContentProps & { granularity: AnalysisResult['granularity'] }) {
  const row = payload?.[0]?.payload as Row | undefined;
  const bucket = row?.bucket;
  if (!active || !bucket) return null;
  const p = pct(bucket, 'praise');
  const c = pct(bucket, 'criticism');
  return (
    <div className="chart-tip">
      <b>
        {bucketLabel(granularity, bucket.index)} of {bucket.period}
      </b>
      <span>{formatRange(bucket)}</span>
      <span>
        {moodLabel('praise')} {p === null ? '—' : `${p.toFixed(1)}%`} · {moodLabel('criticism')}{' '}
        {c === null ? '—' : `${c.toFixed(1)}%`}
      </span>
      <span>
        {formatCount(bucket.commentCount)} comments · {formatCount(bucket.videoCount)} videos
      </span>
      <small>Click to read the comments</small>
    </div>
  );
}
