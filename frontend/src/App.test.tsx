import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { AnalysisError } from './api/errors';
import type { AnalysisService } from './api/service';
import type { AnalysisResult } from './api/types';
import { notableChanges } from './results/changes';
import { headline } from './results/headline';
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

  it('shows live progress on a slow run, and no bar at all when a repeat is served from cache', async () => {
    const { user } = setup(createMockAnalysisService({ latencyMs: 1600, now: () => NOW }));
    await analyze(user, '@creatorlab');

    const run = screen.getByRole('region', { name: 'Reading the comments…' });
    for (const label of ['Finding videos', 'Reading comments', 'Reading the mood of comments', 'Putting results together']) {
      expect(within(run).getByText(label)).toBeInTheDocument();
    }
    expect(within(run).queryByRole('progressbar')).not.toBeInTheDocument(); // not in the first second
    expect(await within(run).findByRole('progressbar', {}, { timeout: 2000 })).toBeInTheDocument();
    expect(await screen.findByRole('note', { name: 'Demo data notice' }, { timeout: 3000 })).toBeInTheDocument();

    // The same request again: the mock answers from its cache in 0.3 s, like the backend's reuse.
    await user.click(screen.getByRole('button', { name: 'New analysis' }));
    let barSeen = false;
    const observer = new MutationObserver(() => {
      barSeen ||= document.querySelector('[role="progressbar"]') !== null;
    });
    observer.observe(document.body, { childList: true, subtree: true });
    await analyze(user, '@creatorlab');
    expect(await screen.findByRole('note', { name: 'Demo data notice' }, { timeout: 3000 })).toBeInTheDocument();
    observer.disconnect();
    expect(barSeen).toBe(false);
  });
});

describe('results', () => {
  it('states the finding and the figures computed from the analysis', async () => {
    const { user } = setup();
    expect(screen.getByRole('banner')).toHaveTextContent('Demo data');
    await analyze(user, '@CreatorLab');
    const expected = await expectedResult();
    const { A, B } = expected.periods;

    const title = await screen.findByRole('heading', { level: 2, name: headline(expected) });
    await waitFor(() => expect(title).toHaveFocus());
    expect(title.nextElementSibling).toHaveTextContent(
      `@creatorlab · May 16 to Aug 13 vs Aug 14 to Nov 11 · ${formatCount(A.commentCount + B.commentCount)} comments from ${formatCount(A.videoCount + B.videoCount)} videos`,
    );
    expect(screen.getByRole('note', { name: 'Demo data notice' })).toBeInTheDocument();

    const tile = (label: string) => screen.getByText(label, { selector: '.fg span' }).closest('.fg')!;
    expect(tile('Comments analyzed')).toHaveTextContent(formatCount(A.commentCount + B.commentCount));
    expect(tile('Loved it')).toHaveTextContent(formatPercent(sentimentShare(B.sentiment, 'praise')));
    expect(tile('Loved it')).toHaveTextContent(`from ${formatPercent(sentimentShare(A.sentiment, 'praise'))}`);
    expect(tile('Likes per comment')).toHaveTextContent((B.likeCount / B.commentCount).toFixed(1));

    for (const name of ['Mood week by week', 'Overall mood', 'What people talk about']) {
      expect(screen.getByRole('region', { name })).toBeInTheDocument();
    }
    const topB = expected.keywords.B[0]!;
    expect(
      screen.getByRole('button', { name: new RegExp(`^${topB.term} ${formatCount(topB.count)} comments in period B`) }),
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
    await screen.findByRole('region', { name: 'Overall mood' });
    expect(notice()).not.toBeInTheDocument();
  });

  it.each([
    ['videoCapHit', (r: AnalysisResult) => ({ ...r, periods: { ...r.periods, B: { ...r.periods.B, videoCapHit: true } } })],
    ['commentCapHitVideos', (r: AnalysisResult) => ({ ...r, periods: { ...r.periods, A: { ...r.periods.A, commentCapHitVideos: 2 } } })],
    ['quotaLimited', (r: AnalysisResult) => ({ ...r, quotaLimited: true })],
  ])('is a quiet chip under the headline when %s is set', async (_flag, patch) => {
    const { user } = setup(withCoverage(patch));
    await analyze(user, '@creatorlab');
    const chip = await screen.findByRole('note', { name: 'Partial data notice' });
    expect(chip).toHaveTextContent('Partial data: video/comment limits or the daily quota were reached');
    expect(chip.closest('.head')).not.toBeNull();
  });
});

describe('evidence drawer', () => {
  const dialog = () => screen.getByRole('dialog');

  it('opens from a keyword row with the matching total, and Esc returns focus to the row', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const keyword = (await expectedResult()).keywords.B[0]!;
    const row = await screen.findByRole('button', { name: new RegExp(`^${keyword.term} [\\d,]+ comments in period B:`) });

    await user.click(row);

    expect(within(dialog()).getByRole('heading', { name: `“${keyword.term}”` })).toBeInTheDocument();
    expect(await within(dialog()).findByText(`${formatCount(keyword.count)} comments mention it in period B. Showing the most liked.`)).toBeInTheDocument();
    const items = within(within(dialog()).getByRole('list', { name: 'Comments' })).getAllByRole('listitem');
    expect(items.length).toBeGreaterThan(0);
    expect(within(dialog()).queryAllByRole('link')).toHaveLength(0); // demo comments are never linked
    expect(within(dialog()).getByRole('button', { name: 'Close' })).toHaveFocus();

    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(row).toHaveFocus();
  });

  it('links each comment to YouTube for real (non-demo) results', async () => {
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    const real: AnalysisService = {
      ...base,
      source: 'youtube',
      runAnalysis: async (request, options) => ({ ...(await base.runAnalysis(request, options)), source: 'youtube' }),
    };
    const { user } = setup(real);
    await analyze(user, '@creatorlab');
    const keyword = (await expectedResult()).keywords.B[0]!;
    await user.click(await screen.findByRole('button', { name: new RegExp(`^${keyword.term} [\\d,]+ comments in period B:`) }));

    const links = await within(dialog()).findAllByRole('link', { name: /Open on YouTube/ });
    expect(links[0]).toHaveAttribute('href', expect.stringMatching(/^https:\/\/www\.youtube\.com\/watch\?v=[\w-]{11}&lc=/));
    expect(links[0]).toHaveAttribute('target', '_blank');
    expect(screen.queryByRole('note', { name: 'Demo data notice' })).not.toBeInTheDocument();
  });

  it('narrows by mood chip and loads more pages', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const keyword = (await expectedResult()).keywords.B[0]!;
    await user.click(await screen.findByRole('button', { name: new RegExp(`^${keyword.term} [\\d,]+ comments in period B:`) }));
    await within(dialog()).findByRole('list', { name: 'Comments' });

    await user.click(within(dialog()).getByRole('radio', { name: 'Not a fan' }));
    expect(
      await within(dialog()).findByText(`${formatCount(keyword.sentiment.criticism)} “Not a fan” comments mention it in period B. Showing the most liked.`),
    ).toBeInTheDocument();
    for (const item of within(within(dialog()).getByRole('list', { name: 'Comments' })).getAllByRole('listitem')) {
      expect(within(item).getByText('Not a fan')).toBeInTheDocument();
    }

    await user.click(within(dialog()).getByRole('radio', { name: 'All' }));
    await within(dialog()).findByRole('list', { name: 'Comments' });
    const before = within(within(dialog()).getByRole('list', { name: 'Comments' })).getAllByRole('listitem').length;
    await user.click(within(dialog()).getByRole('button', { name: 'Show more' }));
    await waitFor(() =>
      expect(within(within(dialog()).getByRole('list', { name: 'Comments' })).getAllByRole('listitem').length).toBeGreaterThan(before),
    );
  });

  it('opens from an overall-mood segment, without mood chips, and closes from the backdrop', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const expected = await expectedResult();
    await user.click(await screen.findByRole('button', { name: /^Period A: Loved it \d+%/ }));

    expect(within(dialog()).getByRole('heading', { name: '“Loved it”' })).toBeInTheDocument();
    expect(
      await within(dialog()).findByText(`${formatCount(expected.periods.A.sentiment.praise)} comments in period A. Showing the most liked.`),
    ).toBeInTheDocument();
    expect(within(dialog()).queryByRole('radio')).not.toBeInTheDocument();

    fireEvent.mouseDown(document.querySelector('.shade')!);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('opens a week of the trend from "View as table"', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const bucket = (await expectedResult()).trend.find((b) => b.period === 'B' && b.commentCount > 0)!;
    await user.click(await screen.findByRole('button', { name: 'View as table' }));
    await user.click(screen.getByRole('button', { name: `Read the ${formatCount(bucket.commentCount)} comments of Week ${bucket.index + 1} of B` }));

    expect(within(dialog()).getByRole('heading', { name: `“Week ${bucket.index + 1} of B”` })).toBeInTheDocument();
    expect(await within(dialog()).findByText(new RegExp(`^${formatCount(bucket.commentCount)} comments on videos published`))).toBeInTheDocument();
    await user.click(within(dialog()).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('change cards open the term across both periods and show a quote from period B', async () => {
    const { user } = setup();
    await analyze(user, '@creatorlab');
    const changes = notableChanges(await expectedResult());
    if (changes.length === 0) {
      expect(screen.queryByRole('heading', { name: 'What notably changed' })).not.toBeInTheDocument();
      return;
    }
    const card = await screen.findByRole('button', { name: new RegExp(changes[0]!.title) });
    await waitFor(() => expect(card.querySelector('.q')).not.toBeNull());
    expect(card).toHaveTextContent(/→ [\d,]+ mentions/);

    await user.click(card);
    expect(within(dialog()).getByRole('heading', { name: `“${changes[0]!.term}”` })).toBeInTheDocument();
    expect(await within(dialog()).findByText(/comments? mentions? it\. Showing the most liked\./)).toBeInTheDocument();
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

  const failingAnalysis = (error: AnalysisError): AnalysisService => {
    const base = createMockAnalysisService({ latencyMs: 0, now: () => NOW });
    return { ...base, runAnalysis: () => Promise.reject(error) };
  };

  it('an unknown channel from the analysis reopens step 1 inline instead of showing a card', async () => {
    const { user } = setup(failingAnalysis(new AnalysisError('INVALID_CHANNEL', 'No YouTube channel matches @creatorlab.')));
    await analyze(user, '@creatorlab');

    await waitFor(() => expect(step('Channel')).not.toHaveClass('done'));
    expect(within(step('Channel')).getByText('No YouTube channel matches @creatorlab.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Channel' })).toHaveFocus());
  });

  it('a quota error from the analysis is a calm card with the reset time and no button', async () => {
    const error = new AnalysisError('QUOTA_EXHAUSTED', 'Quota used up.', { retryAt: '2026-11-12T08:00:00Z' });
    const { user } = setup(failingAnalysis(error));
    await analyze(user, '@creatorlab');

    const card = await screen.findByRole('alert');
    expect(card).toHaveTextContent('Daily YouTube quota reached');
    expect(card).toHaveTextContent(/resets at midnight Pacific time/);
    expect(within(card).queryByRole('button')).not.toBeInTheDocument();
    expect(card.closest('.col')).not.toBeNull(); // inside the step column, not over the page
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
    expect(alert).toHaveTextContent("Can't reach the analysis service");
    await user.click(within(alert).getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.getByRole('note', { name: 'Demo data notice' })).toBeInTheDocument());
    expect(calls).toBe(2);
  });
});
