import type { ApiErrorBody } from './errors';

/**
 * Domain types shared by the UI and every AnalysisService implementation.
 *
 * These are the v1 JSON contract described in `docs/api-contract.md`. The
 * backend's copy is `backend/api/schemas.py` (Pydantic, camelCase on the wire);
 * change all three together. `tests/test_contract.py` in the backend fails if
 * `SENTIMENTS`, `PERIOD_IDS` or `API_ERROR_CODES` (./errors.ts) drift, and
 * `fixtures/contract/*.json` holds example payloads both sides agree on.
 */

export const SENTIMENTS = ['praise', 'neutral', 'criticism'] as const;
export type Sentiment = (typeof SENTIMENTS)[number];

export const PERIOD_IDS = ['A', 'B'] as const;
export type PeriodId = (typeof PERIOD_IDS)[number];

/**
 * The part of an analysis job that is running (or ran last): finding videos,
 * reading their comments and replies, reading the mood of each comment,
 * finding what people talk about. In this order.
 */
export const PHASES = ['videos', 'comments', 'mood', 'keywords'] as const;
export type Phase = (typeof PHASES)[number];

/** Inclusive calendar-date range. Both ends are ISO `YYYY-MM-DD`. */
export interface DateRange {
  start: string;
  end: string;
}

/**
 * Which timestamp decides whether a comment belongs to a period. Only
 * `videoPublishedAt` is supported; the backend rejects anything else with
 * `INVALID_REQUEST`. (`commentPublishedAt` is reserved: the backend stores both
 * dates, but selects videos by publish date.)
 */
export type GroupBy = 'videoPublishedAt';

/** Body of `POST /analyses`. */
export interface AnalysisRequest {
  /**
   * Normalized channel reference: `@handle` (lowercase) or a `UC…` channel ID.
   * The backend also accepts youtube.com `/@handle`, `/channel/UC…` and `/user/…` URLs.
   */
  channel: string;
  periodA: DateRange;
  periodB: DateRange;
  groupBy: GroupBy;
  /** Videos (from `listVideos`) the viewer unticked. Part of the analysis key. */
  excludedVideoIds?: string[];
}

/** Query for `GET /videos`: the channel and periods of a future analysis. */
export interface VideoRequest {
  channel: string;
  periodA: DateRange;
  periodB: DateRange;
}

/** A video an analysis of these periods would use (the newest 50 per period). */
export interface VideoSummary {
  id: string;
  title: string;
  publishedAt: string;
  /** YouTube's thumbnail; null for the demo mock's made-up videos (the UI draws a tile). */
  thumbnailUrl: string | null;
  period: PeriodId;
}

/** Where the numbers came from. The UI labels anything but `youtube` as demo data. */
export type DataSource = 'demo' | 'youtube';

export type SentimentCounts = Record<Sentiment, number>;

export interface ChannelInfo {
  id: string;
  /** Lowercase with a leading `@` (e.g. `@creatorlab`), or null if unknown. */
  handle: string | null;
  title: string;
  url: string;
}

export interface PeriodSummary {
  period: PeriodId;
  range: DateRange;
  /** Videos published in the range whose comments were analyzed. */
  videoCount: number;
  /** Videos published in the range that were skipped (e.g. comments disabled). */
  videosSkipped: number;
  /** Comments analyzed. Always equals the sum of `sentiment`. */
  commentCount: number;
  /** Sum of likes on those comments; likes per comment = likeCount / commentCount. */
  likeCount: number;
  sentiment: SentimentCounts;
  /**
   * More videos were published in the range than the backend's per-period cap
   * (50), so only the newest were analyzed. Don't imply full coverage.
   */
  videoCapHit: boolean;
  /** Analyzed videos where only the newest 2,000 comment threads were fetched. */
  commentCapHitVideos: number;
}

export type TrendGranularity = 'week' | 'month';

/** One time bucket inside a period, grouped by video publication date. */
export interface TrendBucket {
  period: PeriodId;
  /** 0-based position inside its period, so periods can be overlaid. */
  index: number;
  start: string;
  end: string;
  videoCount: number;
  commentCount: number;
  sentiment: SentimentCounts;
}

export interface KeywordStat {
  term: string;
  /**
   * Number of comments in the period that mention the term (not occurrences).
   * Equals the sum of `sentiment`, and the evidence `total` for this keyword.
   */
  count: number;
  sentiment: SentimentCounts;
}

/** The finished result of an analysis (`status: "done"`). */
export interface AnalysisResult {
  key: string;
  source: DataSource;
  channel: ChannelInfo;
  groupBy: GroupBy;
  generatedAt: string;
  granularity: TrendGranularity;
  periods: Record<PeriodId, PeriodSummary>;
  /** Buckets for both periods, ordered by period then index. */
  trend: TrendBucket[];
  /** Top keywords per period, highest count first. */
  keywords: Record<PeriodId, KeywordStat[]>;
  /**
   * The daily YouTube quota's soft limit was reached while collecting, so some
   * comments may be missing or older than usual.
   */
  quotaLimited: boolean;
}

export type AnalysisStatus = 'queued' | 'running' | 'done' | 'error';

/**
 * Live progress of an analysis (`AnalysisJob.progress`). Each count is null
 * until the phase that sets it starts, then keeps its last value.
 */
export interface AnalysisProgress {
  /** The part running now (or reached last). */
  phase: Phase;
  /** Comments phase: videos whose comments are read so far… */
  videosDone: number | null;
  /** …of the videos selected. */
  videosTotal: number | null;
  /** Comments collected so far (updates per page while reading comments). */
  commentsFound: number | null;
  /** Mood phase: comments labeled so far… */
  commentsLabeled: number | null;
  /** …of those that need the model (comments labeled before are skipped; 0 if none). */
  commentsToLabel: number | null;
  /** ISO 8601 UTC: when the job last reported progress. */
  updatedAt: string;
}

/** What `onProgress` reports while an analysis runs. */
export interface AnalysisUpdate {
  status: AnalysisStatus;
  /** Human-readable step from the backend, e.g. "Fetching comments (3 of 40 videos)". For logs; don't parse. */
  step: string | null;
  /** Null while queued. */
  progress: AnalysisProgress | null;
}

/** Response of `POST /analyses` and `GET /analyses/{key}`. */
export interface AnalysisJob extends AnalysisUpdate {
  key: string;
  /** Set exactly when `status` is `error`. Map it with `fromApiError` (./errors.ts). */
  error: ApiErrorBody | null;
  /** Set exactly when `status` is `done`. */
  result: AnalysisResult | null;
}

/** Query for `GET /analyses/{key}/comments`. Every field narrows the set. */
export interface CommentFilter {
  period?: PeriodId;
  sentiment?: Sentiment;
  keyword?: string;
  /** Only comments on videos published on or after this date (trend bucket). */
  videoPublishedFrom?: string;
  /** Only comments on videos published on or before this date (trend bucket). */
  videoPublishedTo?: string;
  cursor?: string | null;
  limit?: number;
}

export interface VideoRef {
  id: string;
  title: string;
  publishedAt: string;
  url: string;
}

export interface CommentEvidence {
  id: string;
  /** Plain text (YouTube `textOriginal`). Render as text, never as HTML. */
  text: string;
  /** YouTube display name; null for comments stored before names were collected. */
  authorName: string | null;
  likeCount: number;
  publishedAt: string;
  sentiment: Sentiment;
  period: PeriodId;
  isReply: boolean;
  video: VideoRef;
  /** Link to the comment on YouTube (`watch?v=…&lc=…`). */
  url: string;
}

export interface CommentPage {
  items: CommentEvidence[];
  /** Total comments matching the filter, across all pages. */
  total: number;
  nextCursor: string | null;
}
