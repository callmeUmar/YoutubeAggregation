import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';

/** The GitHub Pages demo is served from https://<user>.github.io/YoutubeAggregation/. */
const PAGES_BASE = '/YoutubeAggregation/';

export default defineConfig(({ mode }) => {
  // `vite build --mode pages` (npm run build:pages): the public demo, which must run on the
  // mock service only. Refuse a backend URL from the environment or any .env file.
  if (mode === 'pages' && 'VITE_API_BASE_URL' in loadEnv(mode, process.cwd(), 'VITE_')) {
    throw new Error(
      'VITE_API_BASE_URL is set, but the GitHub Pages demo must use the mock service only. ' +
        'Unset it (environment and frontend/.env* files) and build again.',
    );
  }

  return {
    // Only the Pages build lives under a sub-path; dev, tests and Docker stay at /.
    base: mode === 'pages' ? PAGES_BASE : '/',
    plugins: [react()],
    server: {
      // Matches the backend's default CORS_ORIGINS (see ../README.md).
      port: 5173,
      strictPort: true,
    },
    test: {
      environment: 'jsdom',
      globals: false,
      setupFiles: ['./src/test/setup.ts'],
      css: false,
      restoreMocks: true,
    },
  };
});
