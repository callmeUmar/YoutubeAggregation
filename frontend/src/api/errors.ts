/**
 * Error codes the UI knows how to explain. Each has its own copy in
 * `dashboard/StatusViews.tsx`. Wire codes from the backend are mapped onto
 * these by `fromApiError`; anything without its own copy becomes `UNKNOWN`.
 */
export const ANALYSIS_ERROR_CODES = [
  'INVALID_CHANNEL',
  'COMMENTS_UNAVAILABLE',
  'QUOTA_EXHAUSTED',
  'NETWORK',
  'UNKNOWN',
] as const;

export type AnalysisErrorCode = (typeof ANALYSIS_ERROR_CODES)[number];

/**
 * `error.code` values the backend sends (`ApiErrorCode` in
 * `backend/api/schemas.py`; the backend tests fail if this list drifts).
 * `NETWORK` is client-side only and never comes from the backend.
 */
export const API_ERROR_CODES = [
  'INVALID_CHANNEL',
  'COMMENTS_UNAVAILABLE',
  'QUOTA_EXHAUSTED',
  'RATE_LIMITED',
  'INVALID_REQUEST',
  'NOT_FOUND',
  'INTERNAL',
] as const;

export type ApiErrorCode = (typeof API_ERROR_CODES)[number];

/**
 * The backend's error body: the `error` of a failed job, and the `error` of
 * every non-2xx response (`{ "error": ApiErrorBody }`). `code` is a plain
 * string so a code added later on the backend is still accepted (as UNKNOWN).
 */
export interface ApiErrorBody {
  code: ApiErrorCode | (string & {});
  message: string;
  /** ISO UTC timestamp after which retrying should work (quota reset), or null. */
  retryAt: string | null;
}

export class AnalysisError extends Error {
  readonly code: AnalysisErrorCode;
  /** ISO timestamp after which retrying is expected to work (quota reset). */
  readonly retryAt: string | null;

  constructor(code: AnalysisErrorCode, message: string, options: { retryAt?: string | null; cause?: unknown } = {}) {
    super(message, { cause: options.cause });
    this.name = 'AnalysisError';
    this.code = code;
    this.retryAt = options.retryAt ?? null;
  }
}

/** Wire codes that have their own UI copy. All others map to `UNKNOWN`. */
const UI_CODES: ReadonlySet<string> = new Set<AnalysisErrorCode>(['INVALID_CHANNEL', 'COMMENTS_UNAVAILABLE', 'QUOTA_EXHAUSTED']);

/** Map a backend error body (job error or response error) onto a UI error. */
export function fromApiError(body: ApiErrorBody): AnalysisError {
  const code = UI_CODES.has(body.code) ? (body.code as AnalysisErrorCode) : 'UNKNOWN';
  return new AnalysisError(code, body.message, { retryAt: body.retryAt, cause: body });
}

/**
 * Map a non-2xx response's parsed JSON onto a UI error. Tolerates bodies that
 * aren't the envelope (e.g. a proxy's HTML error page parsed as null).
 */
export function fromErrorResponse(json: unknown, httpStatus: number): AnalysisError {
  const error = isRecord(json) && isRecord(json.error) ? json.error : null;
  if (error && typeof error.code === 'string') {
    return fromApiError({
      code: error.code,
      message: typeof error.message === 'string' && error.message ? error.message : `Request failed (HTTP ${httpStatus}).`,
      retryAt: typeof error.retryAt === 'string' ? error.retryAt : null,
    });
  }
  return new AnalysisError('UNKNOWN', `Request failed (HTTP ${httpStatus}).`, { cause: json });
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/** By name, not `instanceof DOMException`: an abort can come from another realm (e.g. Node's fetch under jsdom). */
export function isAbortError(error: unknown): boolean {
  return typeof error === 'object' && error !== null && (error as { name?: unknown }).name === 'AbortError';
}

export function toAnalysisError(error: unknown): AnalysisError {
  if (error instanceof AnalysisError) return error;
  if (error instanceof TypeError) {
    // fetch() rejects with TypeError when the network is unreachable.
    return new AnalysisError('NETWORK', 'The analysis service could not be reached.', { cause: error });
  }
  const message = error instanceof Error ? error.message : 'Unexpected error.';
  return new AnalysisError('UNKNOWN', message, { cause: error });
}
