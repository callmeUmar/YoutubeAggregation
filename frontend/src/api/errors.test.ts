import { describe, expect, it } from 'vitest';
import { AnalysisError, API_ERROR_CODES, fromApiError, fromErrorResponse } from './errors';

describe('fromApiError', () => {
  it.each(['INVALID_CHANNEL', 'COMMENTS_UNAVAILABLE', 'QUOTA_EXHAUSTED'] as const)(
    'keeps %s, which has its own UI copy',
    (code) => {
      const error = fromApiError({ code, message: 'm', retryAt: null });
      expect(error).toBeInstanceOf(AnalysisError);
      expect(error.code).toBe(code);
      expect(error.message).toBe('m');
    },
  );

  it.each(['RATE_LIMITED', 'INVALID_REQUEST', 'NOT_FOUND', 'INTERNAL', 'SOME_FUTURE_CODE'])(
    'maps %s to UNKNOWN but keeps the server message',
    (code) => {
      const error = fromApiError({ code, message: 'Server says why.', retryAt: null });
      expect(error.code).toBe('UNKNOWN');
      expect(error.message).toBe('Server says why.');
    },
  );

  it('covers every wire code', () => {
    for (const code of API_ERROR_CODES) {
      expect(['INVALID_CHANNEL', 'COMMENTS_UNAVAILABLE', 'QUOTA_EXHAUSTED', 'UNKNOWN']).toContain(
        fromApiError({ code, message: 'm', retryAt: null }).code,
      );
    }
  });

  it('carries retryAt for the quota reset', () => {
    const error = fromApiError({ code: 'QUOTA_EXHAUSTED', message: 'm', retryAt: '2026-11-12T08:00:00Z' });
    expect(error.retryAt).toBe('2026-11-12T08:00:00Z');
  });
});

describe('fromErrorResponse', () => {
  it('unwraps the error envelope', () => {
    const json = {
      error: { code: 'QUOTA_EXHAUSTED', message: 'Quota used up.', retryAt: '2026-11-12T08:00:00Z' },
    };
    const error = fromErrorResponse(json, 429);
    expect(error.code).toBe('QUOTA_EXHAUSTED');
    expect(error.message).toBe('Quota used up.');
    expect(error.retryAt).toBe('2026-11-12T08:00:00Z');
  });

  it.each([null, 'Bad Gateway', { detail: 'not the envelope' }, { error: { message: 'no code' } }])(
    'falls back to UNKNOWN for a body that is not the envelope: %j',
    (json) => {
      const error = fromErrorResponse(json, 502);
      expect(error.code).toBe('UNKNOWN');
      expect(error.message).toBe('Request failed (HTTP 502).');
      expect(error.retryAt).toBeNull();
    },
  );

  it('fills in a message when the envelope has none', () => {
    expect(fromErrorResponse({ error: { code: 'INTERNAL', message: '' } }, 500).message).toBe(
      'Request failed (HTTP 500).',
    );
  });
});
