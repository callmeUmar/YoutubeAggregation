import { AnalysisError, fromApiError, fromErrorResponse, isAbortError, toAnalysisError } from './errors';
import type { AnalysisService, RequestOptions, RunAnalysisOptions } from './service';
import type {
  AnalysisJob,
  AnalysisRequest,
  AnalysisResult,
  CommentFilter,
  CommentPage,
  VideoRequest,
  VideoSummary,
} from './types';

export interface HttpServiceOptions {
  /** Backend origin, e.g. `http://localhost:8000` (a trailing slash is fine). */
  baseUrl: string;
  /** Delay between `GET /analyses/{key}` polls. */
  pollIntervalMs?: number;
  /** Injected in tests. */
  fetch?: typeof fetch;
}

const DEFAULT_POLL_MS = 1000;

/**
 * The real backend (see docs/api-contract.md):
 *   - `runAnalysis`: `POST /analyses`, then poll `GET /analyses/{key}` until
 *     `done` or `error`, reporting status/progress/step through `onProgress`.
 *   - `getComments`: `GET /analyses/{key}/comments` with the filter as query params.
 * Every failure rejects with an `AnalysisError`; an abort rejects with the
 * `AbortError` itself, which the hooks ignore.
 */
export function createHttpAnalysisService(options: HttpServiceOptions): AnalysisService {
  const baseUrl = options.baseUrl.replace(/\/+$/, '');
  const pollMs = options.pollIntervalMs ?? DEFAULT_POLL_MS;
  const fetchImpl = options.fetch ?? ((input, init) => fetch(input, init));

  async function call<T>(method: 'GET' | 'POST', path: string, body: unknown, signal?: AbortSignal): Promise<T> {
    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        method,
        headers: body === undefined ? { Accept: 'application/json' } : { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
      });
    } catch (error) {
      if (isAbortError(error)) throw error;
      throw toAnalysisError(error); // fetch rejects with TypeError when the server can't be reached -> NETWORK
    }
    let json: unknown = null; // stays null for a body that isn't JSON, e.g. a proxy's HTML error page
    try {
      json = await response.json();
    } catch (error) {
      if (isAbortError(error)) throw error;
    }
    if (!response.ok) throw fromErrorResponse(json, response.status);
    return json as T;
  }

  return {
    source: 'youtube',

    async listVideos({ channel, periodA, periodB }: VideoRequest, { signal }: RequestOptions = {}): Promise<VideoSummary[]> {
      const params = new URLSearchParams({
        channel,
        aStart: periodA.start,
        aEnd: periodA.end,
        bStart: periodB.start,
        bEnd: periodB.end,
      });
      return call<VideoSummary[]>('GET', `/videos?${params.toString()}`, undefined, signal);
    },

    async runAnalysis(request: AnalysisRequest, { signal, onProgress }: RunAnalysisOptions = {}): Promise<AnalysisResult> {
      let job = await call<AnalysisJob>('POST', '/analyses', request, signal);
      for (;;) {
        if (job.status === 'done') {
          if (!job.result) throw new AnalysisError('UNKNOWN', 'The analysis finished without a result.');
          onProgress?.({ status: 'done', progress: 100, step: job.step, phase: job.phase, commentsFound: job.commentsFound });
          return job.result;
        }
        if (job.status === 'error') {
          throw job.error ? fromApiError(job.error) : new AnalysisError('UNKNOWN', 'The analysis failed.');
        }
        const { status, progress, step, phase, commentsFound } = job;
        onProgress?.({ status, progress, step, phase, commentsFound });
        await sleep(pollMs, signal);
        job = await call<AnalysisJob>('GET', `/analyses/${encodeURIComponent(job.key)}`, undefined, signal);
      }
    },

    async getComments(key: string, filter: CommentFilter, { signal }: RequestOptions = {}): Promise<CommentPage> {
      const params = new URLSearchParams();
      for (const [name, value] of Object.entries(filter)) {
        if (value !== undefined && value !== null && value !== '') params.set(name, String(value));
      }
      const query = params.toString() ? `?${params.toString()}` : '';
      return call<CommentPage>('GET', `/analyses/${encodeURIComponent(key)}/comments${query}`, undefined, signal);
    },
  };
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}
