import { describe, expect, it, vi } from 'vitest';
import { AnalysisError, isAbortError } from './errors';
import { createHttpAnalysisService } from './httpService';
import { createAnalysisService } from './index';
import type { AnalysisJob, AnalysisRequest, AnalysisResult } from './types';

const REQUEST: AnalysisRequest = {
  channel: '@creatorlab',
  periodA: { start: '2026-05-16', end: '2026-08-13' },
  periodB: { start: '2026-08-14', end: '2026-11-11' },
  groupBy: 'videoPublishedAt',
};
const RESULT = { key: 'k1', source: 'youtube' } as unknown as AnalysisResult;

const job = (patch: Partial<AnalysisJob>): AnalysisJob => ({
  key: 'k1',
  status: 'queued',
  progress: 0,
  step: 'Queued',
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
      json(job({ status: 'running', progress: 40, step: 'Fetching comments (2 of 5 videos)' })),
      json(job({ status: 'done', progress: 100, step: 'Done', result: RESULT })),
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
    expect(progress.mock.calls.map(([p]) => [p.status, p.progress, p.step])).toEqual([
      ['queued', 0, 'Queued'],
      ['running', 40, 'Fetching comments (2 of 5 videos)'],
      ['done', 100, 'Done'],
    ]);
  });

  it('returns a cached result from the first response without polling', async () => {
    const { fetch, calls } = scripted(json(job({ status: 'done', progress: 100, result: RESULT })));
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
