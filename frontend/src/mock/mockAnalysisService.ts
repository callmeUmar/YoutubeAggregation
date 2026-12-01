import { AnalysisError } from '../api/errors';
import type { AnalysisService, RequestOptions, RunAnalysisOptions } from '../api/service';
import type {
  AnalysisProgress,
  AnalysisRequest,
  AnalysisUpdate,
  AnalysisResult,
  CommentFilter,
  CommentPage,
  Phase,
  VideoRequest,
  VideoSummary,
} from '../api/types';
import { localToday } from '../lib/dates';
import { analysisKey, generateDataset, listDemoVideos, mentionsTerm, type MockDataset } from './generateDataset';

/**
 * Reserved demo handles that reproduce each failure the UI must explain.
 * They let us demo and test error states without a backend.
 */
export const DEMO_ERROR_CHANNELS = {
  '@demo-not-found': 'INVALID_CHANNEL',
  '@demo-no-comments': 'COMMENTS_UNAVAILABLE',
  '@demo-quota': 'QUOTA_EXHAUSTED',
  '@demo-offline': 'NETWORK',
} as const;

export const DEMO_SUCCESS_CHANNEL = '@creatorlab';

export interface MockServiceOptions {
  /** How long a first analysis takes (default about 20 s), spread across its phases. Repeats are instant. */
  latencyMs?: number;
  /** Injectable clock, for deterministic tests. */
  now?: () => Date;
}

/** A first run's phases, as shares of `latencyMs`, with the backend's step text. */
const PHASES: ReadonlyArray<{ phase: Phase; share: number; step: string }> = [
  { phase: 'videos', share: 0.1, step: 'Listing videos' },
  { phase: 'comments', share: 0.35, step: 'Fetching comments' },
  { phase: 'mood', share: 0.45, step: 'Analyzing sentiment' },
  { phase: 'keywords', share: 0.1, step: 'Finding keywords' },
];
const DEFAULT_LATENCY_MS = 20_000;
/** A repeated request (cached, like the backend's reuse) finishes in this long. */
const CACHED_RUN_MS = 300;
/** About how often a slow run reports progress. */
const TICK_MS = 500;
/**
 * While labeling, `updatedAt` runs this much faster than real time, so the
 * 20 s demo has the 30 s of data the time-left estimate needs ("about 3 min left").
 */
const LABEL_CLOCK_SPEEDUP = 30;

const DEFAULT_PAGE_SIZE = 20;
const MAX_PAGE_SIZE = 100;
const CACHE_LIMIT = 6;

export function createMockAnalysisService(options: MockServiceOptions = {}): AnalysisService {
  const latencyMs = options.latencyMs ?? DEFAULT_LATENCY_MS;
  const now = options.now ?? (() => new Date());
  const cache = new Map<string, MockDataset>();

  function remember(key: string, dataset: MockDataset) {
    cache.delete(key);
    cache.set(key, dataset);
    if (cache.size > CACHE_LIMIT) {
      const oldest = cache.keys().next().value;
      if (oldest !== undefined) cache.delete(oldest);
    }
  }

  return {
    source: 'demo',

    async listVideos(request: VideoRequest, { signal }: RequestOptions = {}): Promise<VideoSummary[]> {
      await delay(Math.min(latencyMs / 4, 250), signal);
      throwScenarioError(request.channel, now(), { videosOnly: true });
      return listDemoVideos(request);
    },

    async runAnalysis(request: AnalysisRequest, { signal, onProgress }: RunAnalysisOptions = {}): Promise<AnalysisResult> {
      const key = analysisKey(request);
      const cached = cache.get(key);
      const dataset = cached ?? generateDataset(request, localToday(now()), now().toISOString());
      const { A, B } = dataset.result.periods;
      const found = A.commentCount + B.commentCount;
      const videos = A.videoCount + A.videosSkipped + B.videoCount + B.videosSkipped;
      const final: Omit<AnalysisProgress, 'phase' | 'updatedAt'> = {
        videosDone: videos,
        videosTotal: videos,
        commentsFound: found,
        commentsLabeled: found,
        commentsToLabel: found,
      };
      let clock = now().getTime(); // the "server" clock behind updatedAt
      const report = (status: AnalysisUpdate['status'], step: string, progress: Omit<AnalysisProgress, 'updatedAt'>) =>
        onProgress?.({ status, step, progress: { ...progress, updatedAt: new Date(clock).toISOString() } });

      if (cached) {
        await delay(Math.min(latencyMs, CACHED_RUN_MS), signal);
      } else {
        for (const { phase, share, step } of PHASES) {
          const ms = latencyMs * share;
          const ticks = Math.max(1, Math.round(ms / TICK_MS));
          for (let tick = 0; tick <= ticks; tick += 1) {
            report('running', step, { phase, ...counts(phase, tick / ticks, videos, found) });
            if (tick === ticks) break;
            await delay(ms / ticks, signal);
            clock += (ms / ticks) * (phase === 'mood' ? LABEL_CLOCK_SPEEDUP : 1);
          }
          if (phase === 'videos') throwScenarioError(request.channel, now());
          if (phase === 'comments' && found === 0) {
            throw new AnalysisError(
              'COMMENTS_UNAVAILABLE',
              'No comments were found on videos published in either period.',
            );
          }
        }
      }
      remember(key, dataset);
      report('done', 'Done', { phase: 'keywords', ...final });
      return dataset.result;
    },

    async getComments(key: string, filter: CommentFilter, { signal }: RequestOptions = {}): Promise<CommentPage> {
      await delay(Math.min(latencyMs / 4, 250), signal);
      const dataset = cache.get(key);
      if (!dataset) {
        throw new AnalysisError('UNKNOWN', 'This analysis has expired. Run it again to load comments.');
      }
      const matches = dataset.comments
        .filter((c) => !filter.period || c.period === filter.period)
        .filter((c) => !filter.sentiment || c.sentiment === filter.sentiment)
        .filter((c) => !filter.keyword || mentionsTerm(c.text, filter.keyword))
        .filter((c) => !filter.videoPublishedFrom || c.video.publishedAt.slice(0, 10) >= filter.videoPublishedFrom)
        .filter((c) => !filter.videoPublishedTo || c.video.publishedAt.slice(0, 10) <= filter.videoPublishedTo)
        .sort(
          (a, b) =>
            b.likeCount - a.likeCount || b.publishedAt.localeCompare(a.publishedAt) || a.id.localeCompare(b.id),
        );

      const limit = Math.min(Math.max(filter.limit ?? DEFAULT_PAGE_SIZE, 1), MAX_PAGE_SIZE);
      const offset = filter.cursor ? Number.parseInt(filter.cursor, 10) || 0 : 0;
      const items = matches.slice(offset, offset + limit);
      const nextOffset = offset + items.length;
      return {
        items,
        total: matches.length,
        nextCursor: nextOffset < matches.length ? String(nextOffset) : null,
      };
    },
  };
}

/** A slow first run's counts at `share` (0–1) of `phase`; each count stays null until its phase. */
function counts(phase: Phase, share: number, videos: number, found: number): Omit<AnalysisProgress, 'phase' | 'updatedAt'> {
  const none = { videosDone: null, videosTotal: null, commentsFound: null, commentsLabeled: null, commentsToLabel: null };
  switch (phase) {
    case 'videos':
      return none;
    case 'comments':
      return { ...none, videosDone: Math.floor(videos * share), videosTotal: videos, commentsFound: Math.floor(found * share) };
    case 'mood':
      return {
        videosDone: videos,
        videosTotal: videos,
        commentsFound: found,
        commentsLabeled: Math.floor(found * share),
        commentsToLabel: found,
      };
    case 'keywords':
      return { videosDone: videos, videosTotal: videos, commentsFound: found, commentsLabeled: found, commentsToLabel: found };
  }
}

/**
 * Reproduces a demo error. `videosOnly`: the failures listing videos can hit
 * (comments being unavailable only shows up once an analysis runs).
 */
function throwScenarioError(channel: string, now: Date, { videosOnly = false } = {}): void {
  const code = DEMO_ERROR_CHANNELS[channel as keyof typeof DEMO_ERROR_CHANNELS];
  if (videosOnly && code === 'COMMENTS_UNAVAILABLE') return;
  switch (code) {
    case undefined:
      return;
    case 'INVALID_CHANNEL':
      throw new AnalysisError(code, `No YouTube channel matches ${channel}.`);
    case 'COMMENTS_UNAVAILABLE':
      throw new AnalysisError(code, 'Comments are turned off on every video in these periods.');
    case 'QUOTA_EXHAUSTED':
      throw new AnalysisError(code, 'The daily YouTube API quota has been used up.', {
        retryAt: nextPacificMidnight(now).toISOString(),
      });
    case 'NETWORK':
      throw new AnalysisError(code, 'The analysis service could not be reached.');
  }
}

/** The YouTube quota day resets at midnight America/Los_Angeles. */
export function nextPacificMidnight(now: Date): Date {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/Los_Angeles',
    hour: 'numeric',
    minute: 'numeric',
    second: 'numeric',
    hourCycle: 'h23',
  }).formatToParts(now);
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0);
  const elapsed = (get('hour') * 3600 + get('minute') * 60 + get('second')) * 1000 + now.getMilliseconds();
  return new Date(now.getTime() + 86_400_000 - elapsed);
}

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}
