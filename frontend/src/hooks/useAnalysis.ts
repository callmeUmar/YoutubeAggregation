import { useCallback, useEffect, useRef, useState } from 'react';
import { type AnalysisError, isAbortError, toAnalysisError } from '../api/errors';
import type { AnalysisService } from '../api/service';
import type { AnalysisProgress, AnalysisRequest, AnalysisResult } from '../api/types';

export type AnalysisState =
  | { status: 'idle' }
  | { status: 'loading'; request: AnalysisRequest; progress: AnalysisProgress }
  | { status: 'success'; request: AnalysisRequest; result: AnalysisResult }
  | { status: 'error'; request: AnalysisRequest; error: AnalysisError };

const INITIAL_PROGRESS: AnalysisProgress = { status: 'queued', progress: 0, step: 'Queued', phase: null, commentsFound: null };

/**
 * Runs one analysis at a time. Starting a new run aborts the previous one, so
 * a slow earlier response can never overwrite a newer result.
 */
export function useAnalysis(service: AnalysisService, options: { onError?: (error: AnalysisError) => void } = {}) {
  const [state, setState] = useState<AnalysisState>({ status: 'idle' });
  const controllerRef = useRef<AbortController | null>(null);
  const onError = useRef(options.onError);
  useEffect(() => {
    onError.current = options.onError;
  });

  useEffect(() => () => controllerRef.current?.abort(), []);

  const run = useCallback(
    async (request: AnalysisRequest) => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      setState({ status: 'loading', request, progress: INITIAL_PROGRESS });

      try {
        const result = await service.runAnalysis(request, {
          signal: controller.signal,
          onProgress: (progress) => {
            if (!controller.signal.aborted) setState({ status: 'loading', request, progress });
          },
        });
        if (!controller.signal.aborted) setState({ status: 'success', request, result });
      } catch (error) {
        if (isAbortError(error) || controller.signal.aborted) return;
        const failure = toAnalysisError(error);
        setState({ status: 'error', request, error: failure });
        onError.current?.(failure);
      }
    },
    [service],
  );

  /** Abort a running analysis and forget its result ("New analysis", or a step reopened). */
  const reset = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setState({ status: 'idle' });
  }, []);

  return { state, run, reset };
}
