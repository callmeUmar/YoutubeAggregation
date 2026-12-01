import type {
  AnalysisRequest,
  AnalysisResult,
  CommentFilter,
  CommentPage,
  AnalysisUpdate,
  DataSource,
  VideoRequest,
  VideoSummary,
} from './types';

export interface RunAnalysisOptions {
  signal?: AbortSignal;
  /** Called with each new status while the analysis runs, and once more when it is done. */
  onProgress?: (update: AnalysisUpdate) => void;
}

export interface RequestOptions {
  signal?: AbortSignal;
}

/**
 * The only boundary between the UI and wherever analysis data comes from.
 *
 * Phase 1 ships a deterministic mock (`src/mock/mockAnalysisService.ts`).
 * A FastAPI-backed implementation should:
 *   - `runAnalysis`: `POST /analyses`, then poll `GET /analyses/{key}` until
 *     `status` is `done` or `error`, reporting `status`/`step`/`progress` via onProgress.
 *   - `getComments`: `GET /analyses/{key}/comments` with the filter as query params.
 *   - Reject with `AnalysisError` (see ./errors.ts) for every failure.
 * See docs/api-contract.md for the proposed payloads and open questions.
 */
export interface AnalysisService {
  readonly source: DataSource;
  /** `GET /videos`: the videos an analysis of these periods would use, period A first, oldest first. */
  listVideos(request: VideoRequest, options?: RequestOptions): Promise<VideoSummary[]>;
  runAnalysis(request: AnalysisRequest, options?: RunAnalysisOptions): Promise<AnalysisResult>;
  getComments(key: string, filter: CommentFilter, options?: RequestOptions): Promise<CommentPage>;
}
