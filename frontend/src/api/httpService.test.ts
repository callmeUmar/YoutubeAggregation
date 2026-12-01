import { describe, expect, it, vi } from 'vitest';
import { AnalysisError, isAbortError } from './errors';
import { createHttpAnalysisService } from './httpService';
import { createAnalysisService } from './index';
import type { AnalysisJob, AnalysisProgress, AnalysisRequest, AnalysisResult } from './types';

const REQUEST: AnalysisRequest = {
  channel: '@creatorlab',
  periodA: { start: '2026-05-16', end: '2026-08-13' },
  periodB: { start: '2026-08-14', end: '2026-11-11' },
  groupBy: 'videoPublishedAt',
};
const RESULT = { key: 'k1', source: 'youtube' } as unknown as AnalysisResult;

const live = (patch: Partial<AnalysisProgress>): AnalysisProgress => ({
  phase: 'comments',
  videosDone: null,
  videosTotal: null,
  commentsFound: null,
  commentsLabeled: null,
  commentsToLabel: null,
  updatedAt: '2026-12-01T03:12:09Z',
  ...patch,
});

const job = (patch: Partial<AnalysisJob>): AnalysisJob => ({
  key: 'k1',
  status: 'queued',
  step: 'Queued',
  progress: null,
  error: null,
  result: null,
  ...patch,
});

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

/** A fetch that answers each call with the next scripted response and records the calls. */
function scripted(...responses: Array<Response | Error>) {
  const calls: Array<{ url: string; init: RequestInit | undefined }> = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    const next = responses.shift();
    if (!next) throw new Error('unexpected fetch');
    if (next instanceof Error) throw next;
    return next;
  });
  return { fetch: fetchMock as unknown as typeof fetch, calls };
}

describe('runAnalysis', () => {
  it('posts the request, polls until done and reports progress', async () => {
    const { fetch, calls } = scripted(
      json(job({ status: 'queued' }), 202),
      json(job({ status: 'running', step: 'Fetching comments (2 of 5 videos)', progress: live({ videosDone: 2 }) })),
      json(job({ status: 'done', step: 'Done', progress: live({ phase: 'keywords' }), result: RESULT })),
    );
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test/', pollIntervalMs: 0, fetch });
    const progress = vi.fn();

    await expect(service.runAnalysis(REQUEST, { onProgress: progress })).resolves.toEqual(RESULT);

    expect(service.source).toBe('youtube');
    expect(calls.map((c) => [c.init?.method, c.url])).toEqual([
      ['POST', 'http://api.test/analyses'],
      ['GET', 'http://api.test/analyses/k1'],
      ['GET', 'http://api.test/analyses/k1'],
    ]);
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual(REQUEST);
    expect(progress.mock.calls.map(([u]) => [u.status, u.step, u.progress?.phase ?? null])).toEqual([
      ['queued', 'Queued', null],
      ['running', 'Fetching comments (2 of 5 videos)', 'comments'],
      ['done', 'Done', 'keywords'],
    ]);
  });

  it('returns a cached result from the first response without polling', async () => {
    const { fetch, calls } = scripted(json(job({ status: 'done', progress: live({ phase: 'keywords' }), result: RESULT })));
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch });
    await expect(service.runAnalysis(REQUEST)).resolves.toEqual(RESULT);
    expect(calls).toHaveLength(1);
  });

  it('maps a failed job onto the UI error codes', async () => {
    const failed = job({
      status: 'error',
      error: { code: 'COMMENTS_UNAVAILABLE', message: 'No videos were published in these periods.', retryAt: null },
    });
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch: scripted(json(failed)).fetch });

    const error = await service.runAnalysis(REQUEST).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(AnalysisError);
    expect(error).toMatchObject({ code: 'COMMENTS_UNAVAILABLE', message: 'No videos were published in these periods.' });
  });

  it('maps an error response, keeping retryAt', async () => {
    const body = { error: { code: 'QUOTA_EXHAUSTED', message: 'Quota used up.', retryAt: '2026-12-01T08:00:00Z' } };
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch: scripted(json(body, 429)).fetch });

    await expect(service.runAnalysis(REQUEST)).rejects.toMatchObject({
      code: 'QUOTA_EXHAUSTED',
      retryAt: '2026-12-01T08:00:00Z',
    });
  });

  it('treats a non-JSON error page as UNKNOWN and an unreachable server as NETWORK', async () => {
    const html = new Response('<h1>Bad Gateway</h1>', { status: 502 });
    const down = new TypeError('Failed to fetch');
    const { fetch } = scripted(html, down);
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch });

    await expect(service.runAnalysis(REQUEST)).rejects.toMatchObject({ code: 'UNKNOWN', message: 'Request failed (HTTP 502).' });
    await expect(service.runAnalysis(REQUEST)).rejects.toMatchObject({ code: 'NETWORK' });
  });

  it('stops polling when aborted and rejects with the AbortError', async () => {
    const { fetch, calls } = scripted(json(job({ status: 'running' }), 202));
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', pollIntervalMs: 60_000, fetch });
    const controller = new AbortController();

    const running = service.runAnalysis(REQUEST, { signal: controller.signal });
    await vi.waitFor(() => expect(calls).toHaveLength(1));
    controller.abort();

    const error = await running.catch((e: unknown) => e);
    expect(isAbortError(error)).toBe(true);
    expect(calls).toHaveLength(1);
  });
});

describe('getComments', () => {
  it('sends the filter as camelCase query params and skips empty values', async () => {
    const page = { items: [], total: 0, nextCursor: null };
    const { fetch, calls } = scripted(json(page));
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch });

    const result = await service.getComments('k/1', {
      period: 'B',
      sentiment: 'criticism',
      keyword: 'audio quality',
      videoPublishedFrom: '2026-06-06',
      cursor: null,
      limit: 20,
    });

    expect(result).toEqual(page);
    expect(calls[0]!.url).toBe(
      'http://api.test/analyses/k%2F1/comments?period=B&sentiment=criticism&keyword=audio+quality&videoPublishedFrom=2026-06-06&limit=20',
    );
  });
});

describe('createAnalysisService', () => {
  it('uses the backend only when VITE_API_BASE_URL is set', () => {
    expect(createAnalysisService({ VITE_API_BASE_URL: 'http://localhost:8000' }).source).toBe('youtube');
    expect(createAnalysisService({ VITE_API_BASE_URL: '  ' }).source).toBe('demo');
    expect(createAnalysisService({}).source).toBe('demo');
  });
});

describe('step-4 additions', () => {
  it('lists videos with the periods as aStart/aEnd/bStart/bEnd', async () => {
    const videos = [{ id: 'v1', title: 'T', publishedAt: '2026-06-07T16:00:00Z', thumbnailUrl: 'https://i.ytimg.com/vi/v1/mqdefault.jpg', period: 'A' }];
    const { fetch, calls } = scripted(json(videos));
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch });

    await expect(service.listVideos({ channel: '@creator lab', periodA: REQUEST.periodA, periodB: REQUEST.periodB })).resolves.toEqual(videos);
    expect(calls[0]!.url).toBe(
      'http://api.test/videos?channel=%40creator+lab&aStart=2026-05-16&aEnd=2026-08-13&bStart=2026-08-14&bEnd=2026-11-11',
    );
    expect(calls[0]!.init?.method).toBe('GET');
  });

  it('maps a video-list error like any other response', async () => {
    const body = { error: { code: 'INVALID_CHANNEL', message: 'No YouTube channel matches.', retryAt: null } };
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', fetch: scripted(json(body, 404)).fetch });
    await expect(service.listVideos({ channel: '@x', periodA: REQUEST.periodA, periodB: REQUEST.periodB })).rejects.toMatchObject({
      code: 'INVALID_CHANNEL',
    });
  });

  it('sends excludedVideoIds and passes the live progress object through while polling', async () => {
    const reading = live({ videosDone: 3, videosTotal: 12, commentsFound: 1200 });
    const labeling = live({ phase: 'mood', videosDone: 12, videosTotal: 12, commentsFound: 6602, commentsLabeled: 900, commentsToLabel: 4100 });
    const { fetch, calls } = scripted(
      json(job({ status: 'queued' }), 202),
      json(job({ status: 'running', progress: reading })),
      json(job({ status: 'running', progress: labeling })),
      json(job({ status: 'done', step: 'Done', progress: live({ phase: 'keywords', commentsFound: 6602 }), result: RESULT })),
    );
    const service = createHttpAnalysisService({ baseUrl: 'http://api.test', pollIntervalMs: 0, fetch });
    const progress = vi.fn();

    await service.runAnalysis({ ...REQUEST, excludedVideoIds: ['v2'] }, { onProgress: progress });

    expect(JSON.parse(String(calls[0]!.init?.body)).excludedVideoIds).toEqual(['v2']);
    expect(progress.mock.calls.map(([u]) => u.progress)).toEqual([null, reading, labeling, live({ phase: 'keywords', commentsFound: 6602 })]);
  });
});
