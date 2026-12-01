import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import type { AnalysisService } from './api/service';
import type { AnalysisResult } from './api/types';
import { formatCount, formatPercent, sentimentShare } from './lib/format';
import { createMockAnalysisService } from './mock/mockAnalysisService';

const TODAY = '2026-11-11';
const NOW = new Date('2026-11-11T18:00:00Z');

function setup(service: AnalysisService = createMockAnalysisService({ latencyMs: 0, now: () => NOW })) {
  const user = userEvent.setup();
  render(<App service={service} today={TODAY} />);
  return { user, service };
}

type User = ReturnType<typeof userEvent.setup>;
const step = (label: string) => screen.getByRole('region', { name: label });
const next = async (user: User, label: string) =>
  user.click(within(await screen.findByRole('region', { name: label })).getByRole('button', { name: 'Next' }));

/** Steps 1–3 with the default periods (last 90 vs previous 90 days), up to the video list. */
async function goToVideos(user: User, channel: string) {
  const input = screen.getByRole('textbox', { name: 'Channel' });
  await user.clear(input);
  await user.type(input, channel);
  await next(user, 'Channel');
  await next(user, 'Period A');
  await next(user, 'Period B');
  return screen.findByRole('region', { name: 'Videos' });
}

/** The whole flow with every video ticked; the result matches `expectedResult()`. */
async function analyze(user: User, channel: string) {
  const videos = await goToVideos(user, channel);
  await within(videos).findByRole('list', { name: 'Videos' });
  await user.click(within(videos).getByRole('button', { name: 'Analyze comments' }));
}

async function expectedResult(channel = '@creatorlab'): Promise<AnalysisResult> {
  return createMockAnalysisService({ latencyMs: 0, now: () => NOW }).runAnalysis({
    channel,
    periodA: { start: '2026-05-16', end: '2026-08-13' },
    periodB: { start: '2026-08-14', end: '2026-11-11' },
    groupBy: 'videoPublishedAt',
  });
}

function evidencePanel() {
  return screen.getByRole('complementary', { name: /Evidence/ });
}

describe('step flow', () => {
  it('collapses a finished step into a summary row and opens the next one', async () => {
    const { user } = setup();
    await user.type(screen.getByRole('textbox', { name: 'Channel' }), 'youtube.com/@CreatorLab{Enter}');

    expect(step('Channel')).toHaveClass('done');
    expect(within(step('Channel')).getByText('@creatorlab', { selector: '.v' })).toBeInTheDocument();
    await waitFor(() => expect(within(step('Period A')).getByLabelText('From')).toHaveFocus());
    expect(screen.queryByRole('region', { name: 'Period B' })).not.toBeInTheDocument();
  });

  it('Edit reopens a step and keeps the later ones', async () => {
    const { user } = setup();
    await user.type(screen.getByRole('textbox', { name: 'Channel' }), '@creatorlab{Enter}');
    await next(user, 'Period A');

    await user.click(within(step('Channel')).getByRole('button', { name: 'Edit channel' }));

    expect(step('Channel')).not.toHaveClass('done');
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Channel' })).toHaveFocus());
    expect(step('Period A')).toHaveClass('done');
    expect(within(step('Period A')).getByText('May 16 to Aug 13')).toBeInTheDocument();
  });

  it('validates the channel inline and keeps the step open', async () => {
    const { user } = setup();
    const input = screen.getByRole('textbox', { name: 'Channel' });

    await next(user, 'Channel');
    expect(within(step('Channel')).getByText('Enter a channel first.')).toBeInTheDocument();
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveFocus();
    expect(input).toHaveAccessibleDescription('Enter a channel first.');

    await user.type(input, '@ab{Enter}');
    expect(within(step('Channel')).getByText(/Handles are 3–30 characters long/)).toBeInTheDocument();
    await user.clear(input);
    await user.type(input, 'https://youtu.be/dQw4w9WgXcQ{Enter}');
    expect(within(step('Channel')).getByText(/That’s a video link/)).toBeInTheDocument();
    expect(step('Channel')).not.toHaveClass('done');
  });

  it('keeps every date rule: order, future, overlap', async () => {
    const { user } = setup();
    await user.type(screen.getByRole('textbox', { name: 'Channel' }), '@creatorlab{Enter}');
    const periodA = await screen.findByRole('region', { name: 'Period A' });

    fireEvent.change(within(periodA).getByLabelText('From'), { target: { value: '2026-08-01' } });
    fireEvent.change(within(periodA).getByLabelText('To'), { target: { value: '2026-07-01' } });
    await next(user, 'Period A');
    expect(within(periodA).getByText('The start date must be on or before the end date.')).toBeInTheDocument();
    expect(within(periodA).getByLabelText('From')).toHaveFocus();

    fireEvent.change(within(periodA).getByLabelText('To'), { target: { value: '2026-12-01' } });
    await next(user, 'Period A');
    expect(within(periodA).getByText('Dates can’t be in the future.')).toBeInTheDocument();

    fireEvent.change(within(periodA).getByLabelText('To'), { target: { value: '2026-09-01' } });
    await next(user, 'Period A');
    await next(user, 'Period B');
    expect(within(step('Period B')).getByText("The two periods overlap. Pick ranges that don't.")).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Videos' })).not.toBeInTheDocument();
  });

  it('fills a period from the concept’s chips, computed from today', async () => {
    const { user } = setup();
    await user.type(screen.getByRole('textbox', { name: 'Channel' }), '@creatorlab{Enter}');
    const periodA = await screen.findByRole('region', { name: 'Period A' });

    await user.click(within(periodA).getByRole('button', { name: 'Last summer (Jun–Aug)' }));
    expect(within(periodA).getByLabelText('From')).toHaveValue('2026-06-01');
    expect(within(periodA).getByLabelText('To')).toHaveValue('2026-08-31');
    await user.click(within(periodA).getByRole('button', { name: 'Jan to Mar' }));
    expect(within(periodA).getByLabelText('To')).toHaveValue('2026-03-31');

    await next(user, 'Period A');
    const periodB = await screen.findByRole('region', { name: 'Period B' });
    await user.click(within(periodB).getByRole('button', { name: 'Last 3 months' }));
    expect(within(periodB).getByLabelText('From')).toHaveValue('2026-09-01');
    await user.click(within(periodB).getByRole('button', { name: 'Last 30 days' }));
    expect(within(periodB).getByLabelText('From')).toHaveValue('2026-10-12');
    expect(within(periodB).getByLabelText('To')).toHaveValue(TODAY);
  });

  it('lists the videos ticked, sends unticked ones as excludedVideoIds, and needs at least one', async () => {
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    const runAnalysis = vi.fn(base.runAnalysis);
    const { user } = setup({ ...base, runAnalysis });
    const videos = await goToVideos(user, '@creatorlab');
    const boxes = within(await within(videos).findByRole('list', { name: 'Videos' })).getAllByRole('checkbox');
    expect(boxes.length).toBeGreaterThan(2);
    expect(boxes.every((box) => (box as HTMLInputElement).checked)).toBe(true);

    for (const box of boxes) await user.click(box);
    await user.click(within(videos).getByRole('button', { name: 'Analyze comments' }));
    expect(within(videos).getByText('Pick at least one video.')).toBeInTheDocument();
    expect(runAnalysis).not.toHaveBeenCalled();

    for (const box of boxes.slice(1)) await user.click(box);
    await user.click(within(videos).getByRole('button', { name: 'Analyze comments' }));
    expect(step('Videos')).toHaveClass('done');
    expect(within(step('Videos')).getByText(`${boxes.length - 1} of ${boxes.length} videos`)).toBeInTheDocument();
    const listed = await base.listVideos({
      channel: '@creatorlab',
      periodA: { start: '2026-05-16', end: '2026-08-13' },
      periodB: { start: '2026-08-14', end: '2026-11-11' },
    });
    expect(runAnalysis.mock.calls[0]![0].excludedVideoIds).toEqual([listed[0]!.id]);
  });

  it('"New analysis" cancels and returns to step 1, keeping the inputs', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    await screen.findByRole('note', { name: 'Demo data notice' });

    await user.click(screen.getByRole('button', { name: 'New analysis' }));

    expect(screen.queryByRole('note', { name: 'Demo data notice' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Period A' })).not.toBeInTheDocument();
    expect(step('Channel')).not.toHaveClass('done');
    expect(screen.getByRole('textbox', { name: 'Channel' })).toHaveValue('@creatorlab');
  });

  it('shows the analyzing checklist while the job runs', async () => {
    const { user } = setup(createMockAnalysisService({ latencyMs: 300, now: () => NOW }));
    await analyze(user, '@creatorlab');

    expect(screen.getByRole('heading', { name: 'Reading the comments…' })).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toBeInTheDocument();
    expect(screen.getByText('Finding videos in both periods')).toBeInTheDocument();
    expect(await screen.findByText(/^Reading [\d,]+ comments and replies/)).toBeInTheDocument();
    expect(await screen.findByRole('note', { name: 'Demo data notice' }, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
  });
});

describe('demo analysis rendering', () => {
  it('labels results as demo data and shows summary numbers from the analysis', async () => {
    const { user } = setup();
    expect(screen.getByRole('banner')).toHaveTextContent('Demo data');
    await analyze(user, '@CreatorLab');

    expect(await screen.findByRole('note', { name: 'Demo data notice' })).toHaveTextContent(
      /DEMO DATA.*not from the YouTube API/,
    );
    expect(screen.getByRole('heading', { name: /Creatorlab/ })).toBeInTheDocument();

    const expected = await expectedResult();
    const summary = screen.getByRole('region', { name: 'Summary' });

    const videos = within(summary).getByRole('heading', { name: 'Videos analyzed' }).closest('li')!;
    expect(videos).toHaveTextContent(formatCount(expected.periods.A.videoCount));
    expect(videos).toHaveTextContent(formatCount(expected.periods.B.videoCount));

    const comments = within(summary).getByRole('heading', { name: 'Comments analyzed' }).closest('li')!;
    expect(comments).toHaveTextContent(formatCount(expected.periods.B.commentCount));

    const praise = within(summary).getByRole('heading', { name: 'Loved it' }).closest('li')!;
    expect(praise).toHaveTextContent(formatPercent(sentimentShare(expected.periods.A.sentiment, 'praise')));
    expect(praise).toHaveTextContent(formatPercent(sentimentShare(expected.periods.B.sentiment, 'praise')));

    for (const title of ['Sentiment comparison', 'Trend within each period', 'Top keywords']) {
      expect(screen.getByRole('region', { name: title })).toBeInTheDocument();
    }
    const topB = expected.keywords.B[0]!;
    expect(
      screen.getByRole('button', { name: new RegExp(`^${topB.term}: ${formatCount(topB.count)} comments in Period B`) }),
    ).toBeInTheDocument();
  });

});

describe('coverage notice', () => {
  const withCoverage = (patch: (result: AnalysisResult) => AnalysisResult): AnalysisService => {
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    return { ...base, runAnalysis: async (request, options) => patch(await base.runAnalysis(request, options)) };
  };
  const notice = () => screen.queryByRole('note', { name: 'Partial data notice' });

  it('is hidden when every coverage flag is clear', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    await screen.findByRole('heading', { name: /Creator Lab|creatorlab/i, level: 2 });
    expect(notice()).not.toBeInTheDocument();
  });

  it.each([
    ['videoCapHit', (r: AnalysisResult) => ({ ...r, periods: { ...r.periods, B: { ...r.periods.B, videoCapHit: true } } })],
    ['commentCapHitVideos', (r: AnalysisResult) => ({ ...r, periods: { ...r.periods, A: { ...r.periods.A, commentCapHitVideos: 2 } } })],
    ['quotaLimited', (r: AnalysisResult) => ({ ...r, quotaLimited: true })],
  ])('is shown when %s is set', async (_flag, patch) => {
    const { user } = setup(withCoverage(patch));
    await analyze(user, '@creatorlab');
    expect(await screen.findByRole('note', { name: 'Partial data notice' })).toHaveTextContent(
      'Partial data: video/comment limits or the daily quota were reached.',
    );
  });
});

describe('comment evidence', () => {
  it('shows matching comments with video links when a keyword is selected', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    const keyword = expected.keywords.B[0]!;

    const panel = await screen.findByRole('complementary', { name: /Evidence/ });
    expect(within(panel).getByText(/Select a keyword, a bar, or a trend point/)).toBeInTheDocument();

    const button = screen.getByRole('button', { name: new RegExp(`^${keyword.term}: .* in Period B\\.`) });
    await user.click(button);
    expect(button).toHaveAttribute('aria-pressed', 'true');

    expect(within(panel).getByText(`Comments mentioning “${keyword.term}” in Period B`)).toBeInTheDocument();
    const list = await within(panel).findByRole('list', { name: 'Comments' });
    const items = within(list).getAllByRole('listitem');
    expect(items).toHaveLength(Math.min(20, keyword.count));
    expect(within(panel).getByText(`Showing ${items.length} of ${formatCount(keyword.count)} comments, most liked first`)).toBeInTheDocument();

    for (const item of items) {
      expect(item.querySelector('mark')).toHaveTextContent(new RegExp(keyword.term, 'i'));
      // Demo video IDs are fictional, so they must never link to youtube.com.
      expect(within(item).getByText('(demo video, not linked)')).toBeInTheDocument();
    }
    expect(within(panel).queryAllByRole('link')).toHaveLength(0);
    expect(within(panel).getByText(/videos aren’t linked to YouTube/)).toBeInTheDocument();
  });

  it('links evidence to YouTube videos only for real (non-demo) results', async () => {
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    const real: AnalysisService = {
      ...base,
      source: 'youtube',
      runAnalysis: async (request, options) => ({ ...(await base.runAnalysis(request, options)), source: 'youtube' }),
    };
    const { user } = setup(real);
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    const keyword = expected.keywords.B[0]!;

    await user.click(await screen.findByRole('button', { name: new RegExp(`^${keyword.term}: .* in Period B\\.`) }));
    const list = await within(evidencePanel()).findByRole('list', { name: 'Comments' });
    expect(screen.queryByRole('note', { name: 'Demo data notice' })).not.toBeInTheDocument();
    for (const item of within(list).getAllByRole('listitem')) {
      const link = within(item).getByRole('link', { name: /opens in a new tab/ });
      expect(link).toHaveAttribute('href', expect.stringMatching(/^https:\/\/www\.youtube\.com\/watch\?v=[\w-]{11}$/));
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    }
  });

  it('tags keywords missing from the other period as New (B) or Dropped (A)', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    const inA = new Set(expected.keywords.A.map((k) => k.term));
    const inB = new Set(expected.keywords.B.map((k) => k.term));
    const dropped = expected.keywords.A.find((k) => !inB.has(k.term))!;
    const added = expected.keywords.B.find((k) => !inA.has(k.term))!;

    const keywords = await screen.findByRole('region', { name: 'Top keywords' });
    const term = (name: string, period: string) =>
      within(keywords).getByRole('button', { name: new RegExp(`^${name}: .* in Period ${period}\\.`) });
    expect(term(dropped.term, 'A')).toHaveTextContent('Dropped');
    expect(term(added.term, 'B')).toHaveTextContent('New');
  });

  it('narrows evidence by sentiment and loads more pages', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    const keyword = expected.keywords.A[0]!;

    await user.click(screen.getByRole('button', { name: new RegExp(`^${keyword.term}: .*Period A`) }));
    const panel = evidencePanel();
    await within(panel).findByRole('list', { name: 'Comments' });

    await user.click(within(panel).getByRole('radio', { name: 'Not a fan' }));
    await within(panel).findByText(
      `Showing ${Math.min(20, keyword.sentiment.criticism)} of ${formatCount(keyword.sentiment.criticism)} comments, most liked first`,
    );
    const badges = within(within(panel).getByRole('list', { name: 'Comments' })).getAllByText('Not a fan');
    expect(badges.length).toBe(Math.min(20, keyword.sentiment.criticism));

    await user.click(within(panel).getByRole('radio', { name: 'All' }));
    await within(panel).findByText(new RegExp(`^Showing 20 of ${formatCount(keyword.count)}`));
    await user.click(within(panel).getByRole('button', { name: 'Load more comments' }));
    await within(panel).findByText(new RegExp(`^Showing ${Math.min(40, keyword.count)} of ${formatCount(keyword.count)}`));
  });

  it('opens sentiment evidence from the chart’s data table and clears it', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    const praiseA = expected.periods.A.sentiment.praise;

    const chart = await screen.findByRole('region', { name: 'Sentiment comparison' });
    await user.click(within(chart).getByText('View as table'));
    await user.click(
      within(chart).getByRole('button', { name: `Show ${formatCount(praiseA)} “Loved it” comments from Period A` }),
    );

    const panel = evidencePanel();
    expect(within(panel).getByText('“Loved it” comments in Period A')).toBeInTheDocument();
    await within(panel).findByText(`Showing 20 of ${formatCount(praiseA)} comments, most liked first`);
    // The sentiment is fixed by the selection, so no sentiment filter is offered.
    expect(within(panel).queryByRole('radio', { name: 'Not a fan' })).not.toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: 'Clear' }));
    expect(within(panel).getByText(/Select a keyword, a bar, or a trend point/)).toBeInTheDocument();
  });

  it('opens trend-bucket evidence from the trend table', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    const bucket = expected.trend.find((b) => b.period === 'B' && b.commentCount > 0)!;

    const trend = await screen.findByRole('region', { name: 'Trend within each period' });
    await user.click(within(trend).getByText('View as table'));
    await user.click(
      within(trend).getByRole('button', { name: new RegExp(`^Show comments for Period B, Week ${bucket.index + 1},`) }),
    );

    const panel = evidencePanel();
    expect(within(panel).getByText(new RegExp(`Period B, Week ${bucket.index + 1}`))).toBeInTheDocument();
    await within(panel).findByText(new RegExp(`of ${formatCount(bucket.commentCount)} comments`));
  });
});

describe('error states', () => {
  it('an unknown channel reopens step 1 with the message inline', async () => {
    const { user } = setup();
    await goToVideos(user, '@demo-not-found');

    await waitFor(() => expect(step('Channel')).not.toHaveClass('done'));
    expect(within(step('Channel')).getByText('No YouTube channel matches @demo-not-found.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Channel' })).toHaveFocus());
  });

  it('explains when comments are unavailable and reopens the dates', async () => {
    const { user } = setup();
    await analyze(user, '@demo-no-comments');
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('No comments to analyze');
    await user.click(within(alert).getByRole('button', { name: 'Change dates' }));
    expect(step('Period A')).not.toHaveClass('done');
    await waitFor(() => expect(within(step('Period A')).getByLabelText('From')).toHaveFocus());
  });

  it('explains an exhausted quota with the Pacific-time reset', async () => {
    const { user } = setup();
    const videos = await goToVideos(user, '@demo-quota');
    const alert = await within(videos).findByRole('alert');
    expect(alert).toHaveTextContent(/quota has been used up/);
    expect(alert).toHaveTextContent(/resets at midnight Pacific time/);
    expect(within(alert).queryByRole('button')).not.toBeInTheDocument();
  });

  it('offers a retry when the video list cannot be reached', async () => {
    let calls = 0;
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    const flaky: AnalysisService = {
      ...base,
      listVideos: (request, options) => {
        calls += 1;
        return calls === 1 ? Promise.reject(new TypeError('Failed to fetch')) : base.listVideos(request, options);
      },
    };
    const { user } = setup(flaky);
    const videos = await goToVideos(user, '@creatorlab');
    const alert = await within(videos).findByRole('alert');
    expect(alert).toHaveTextContent("Can't reach the analysis service.");
    await user.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await within(videos).findByRole('list', { name: 'Videos' })).toBeInTheDocument();
  });

  it('offers a retry for network failures', async () => {
    let calls = 0;
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    const flaky: AnalysisService = {
      ...base,
      runAnalysis: (request, options) => {
        calls += 1;
        return calls === 1 ? Promise.reject(new TypeError('Failed to fetch')) : base.runAnalysis(request, options);
      },
    };
    const { user } = setup(flaky);
    await analyze(user, '@creatorlab');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Can’t reach the analysis service');
    await user.click(within(alert).getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.getByRole('note', { name: 'Demo data notice' })).toBeInTheDocument());
    expect(calls).toBe(2);
  });
});
