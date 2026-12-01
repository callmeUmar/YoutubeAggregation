import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AnalysisProgress, AnalysisUpdate } from '../api/types';
import { Analyzing } from './Analyzing';

/** Server time `s` seconds into the run. */
const at = (s: number) => new Date(Date.UTC(2026, 11, 1, 3, 0, 0) + s * 1000).toISOString();

const running = (patch: Partial<AnalysisProgress>): AnalysisUpdate => ({
  status: 'running',
  step: null,
  progress: {
    phase: 'comments',
    videosDone: null,
    videosTotal: null,
    commentsFound: null,
    commentsLabeled: null,
    commentsToLabel: null,
    updatedAt: at(0),
    ...patch,
  },
});
const reading = (found: number, done: number, s = 0) =>
  running({ videosDone: done, videosTotal: 42, commentsFound: found, updatedAt: at(s) });
const labeling = (labeled: number, total: number, s: number) =>
  running({ phase: 'mood', videosDone: 42, videosTotal: 42, commentsFound: total, commentsLabeled: labeled, commentsToLabel: total, updatedAt: at(s) });

const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms));
const live = () => screen.getByRole('status');

beforeEach(() => vi.useFakeTimers({ now: new Date('2026-12-01T03:00:00Z') }));
afterEach(() => vi.useRealTimers());

describe('analyzing screen', () => {
  it('keeps the checklist, ticks finished steps and marks the active one', () => {
    render(<Analyzing update={labeling(0, 100, 0)} />);
    const items = screen.getAllByRole('listitem');

    expect(items.map((li) => li.textContent?.split(/(?<=\))|(?=\d)/)[0])).toEqual([
      'Finding videos (done)',
      'Reading comments (done)',
      'Reading the mood of comments',
      'Putting results together',
    ]);
    expect(items[2]).toHaveAttribute('aria-current', 'step');
    expect(items.filter((li) => li.hasAttribute('aria-current'))).toHaveLength(1);
  });

  it('shows no live details in the first second, so a cached run never flashes a bar', () => {
    render(<Analyzing update={reading(120, 1)} />);
    advance(900);
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.queryByText(/comments found/)).not.toBeInTheDocument();

    advance(200);
    expect(screen.getByRole('progressbar')).toBeInTheDocument();
  });

  it('is indeterminate while comments are found, then determinate while their mood is read', () => {
    const { rerender } = render(<Analyzing update={reading(3240, 18)} />);
    advance(1000);
    let bar = screen.getByRole('progressbar', { name: 'Reading comments' });
    expect(bar).not.toHaveAttribute('aria-valuenow');
    expect(bar).not.toHaveAttribute('aria-valuemax');
    expect(screen.getByText('3,240 comments found · 18 of 42 videos')).toBeInTheDocument();

    rerender(<Analyzing update={labeling(6120, 14501, 20)} />);
    bar = screen.getByRole('progressbar', { name: 'Reading the mood of comments' });
    expect(bar).toHaveAttribute('aria-valuemin', '0');
    expect(bar).toHaveAttribute('aria-valuemax', '14501');
    expect(bar).toHaveAttribute('aria-valuenow', '6120');
    expect(bar).toHaveAttribute('aria-valuetext', '6,120 of 14,501 comments, 42%');
    expect(screen.getByText('6,120 of 14,501 · 42%')).toBeInTheDocument();
  });

  it('shows time left only after 30 s of labeling data, in whole minutes, then "less than a minute"', () => {
    const { rerender } = render(<Analyzing update={labeling(0, 57_000, 0)} />);
    advance(1000);
    rerender(<Analyzing update={labeling(2_000, 57_000, 20)} />);
    expect(screen.queryByText(/left/)).not.toBeInTheDocument();

    rerender(<Analyzing update={labeling(3_000, 57_000, 30)} />);
    expect(screen.getByText('3,000 of 57,000 · 5% · about 9 min left')).toBeInTheDocument();

    rerender(<Analyzing update={labeling(52_000, 57_000, 520)} />);
    expect(screen.getByText(/· less than a minute left$/)).toBeInTheDocument();
  });

  it('says "Updated just now" until no new progress arrives for 30 s', () => {
    const { rerender } = render(<Analyzing update={reading(100, 1)} />);
    advance(1000);
    expect(screen.getByText('Updated just now')).toBeInTheDocument();

    advance(28_000); // 29 s without anything new
    expect(screen.getByText('Updated just now')).toBeInTheDocument();
    advance(11_000);
    expect(screen.getByText('Last update 40s ago')).toBeInTheDocument();

    rerender(<Analyzing update={reading(180, 2, 40)} />);
    expect(screen.getByText('Updated just now')).toBeInTheDocument();
  });

  it('announces a new step at once, and the numbers at most every 15 s', () => {
    const { rerender } = render(<Analyzing update={{ status: 'queued', step: 'Queued', progress: null }} />);
    expect(live()).toHaveTextContent(/^$/); // nothing at first

    rerender(<Analyzing update={reading(0, 0)} />);
    expect(live()).toHaveTextContent('Reading comments');

    for (let s = 1; s <= 14; s += 1) {
      advance(1000);
      rerender(<Analyzing update={reading(100 * s, s, s)} />);
      expect(live()).toHaveTextContent(/^Reading comments$/); // every poll changes the numbers; none is read out
    }
    advance(1000); // 15 s: the latest numbers are read out
    expect(live()).toHaveTextContent('Reading comments: 1,400 comments found, 14 of 42 videos');
    rerender(<Analyzing update={reading(1500, 15, 15)} />);
    expect(live()).toHaveTextContent('Reading comments: 1,400 comments found, 14 of 42 videos'); // the next poll waits

    rerender(<Analyzing update={labeling(0, 4000, 16)} />);
    expect(live()).toHaveTextContent(/^Reading the mood of comments$/);
  });

  it('marks every step done once the job is done, with no live details', () => {
    render(<Analyzing update={{ status: 'done', step: 'Done', progress: null }} />);
    advance(2000);
    expect(screen.getAllByText('(done)', { exact: false })).toHaveLength(4);
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.queryByText('Updated just now')).not.toBeInTheDocument();
  });
});
