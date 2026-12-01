import { useCallback, useEffect, useState } from 'react';
import { type AnalysisError, isAbortError, toAnalysisError } from '../api/errors';
import type { AnalysisService } from '../api/service';
import type { VideoRequest, VideoSummary } from '../api/types';

export type VideoListState =
  | { status: 'idle' }
  | { status: 'loading'; key: string }
  | { status: 'success'; key: string; videos: VideoSummary[] }
  | { status: 'error'; key: string; error: AnalysisError };

export const videoRequestKey = (r: VideoRequest) =>
  [r.channel, r.periodA.start, r.periodA.end, r.periodB.start, r.periodB.end].join('|');

interface Loaded {
  key: string;
  attempt: number;
  videos?: VideoSummary[];
  error?: AnalysisError;
}

/**
 * Loads `GET /videos` for the latest non-null request. Passing `null` (an
 * earlier step reopened) keeps the last list, and coming back with the same
 * channel and dates doesn't refetch. Outdated responses are aborted.
 */
export function useVideoList(service: AnalysisService, request: VideoRequest | null) {
  const key = request ? videoRequestKey(request) : null;
  const [active, setActive] = useState<{ key: string; request: VideoRequest } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  // A new request (by value) becomes the active one; adjusting state during render.
  if (request && key && key !== active?.key) setActive({ key, request });

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const { key: activeKey, request: activeRequest } = active;
    service
      .listVideos(activeRequest, { signal: controller.signal })
      .then((videos) => {
        if (!controller.signal.aborted) setLoaded({ key: activeKey, attempt, videos });
      })
      .catch((error: unknown) => {
        if (isAbortError(error) || controller.signal.aborted) return;
        setLoaded({ key: activeKey, attempt, error: toAnalysisError(error) });
      });
    return () => controller.abort();
  }, [service, active, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  let state: VideoListState = { status: 'idle' };
  if (active) {
    const current = loaded && loaded.key === active.key && loaded.attempt === attempt ? loaded : null;
    state = !current
      ? { status: 'loading', key: active.key }
      : current.error
        ? { status: 'error', key: active.key, error: current.error }
        : { status: 'success', key: active.key, videos: current.videos ?? [] };
  }
  return { state, retry };
}
