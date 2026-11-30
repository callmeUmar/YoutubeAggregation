import { createMockAnalysisService } from '../mock/mockAnalysisService';
import { createHttpAnalysisService } from './httpService';
import type { AnalysisService } from './service';

export type { AnalysisService } from './service';
export { AnalysisError, type AnalysisErrorCode } from './errors';

/**
 * Picks the data source for the app.
 *
 * - `VITE_API_BASE_URL` set (e.g. `http://localhost:8000`): the real backend.
 * - Otherwise: the deterministic DEMO DATA mock, so the UI works without a backend.
 */
export function createAnalysisService(env: Pick<ImportMetaEnv, 'VITE_API_BASE_URL'> = import.meta.env): AnalysisService {
  const baseUrl = env.VITE_API_BASE_URL?.trim();
  return baseUrl ? createHttpAnalysisService({ baseUrl }) : createMockAnalysisService();
}
