# Aggregator: Frontend

**Aggregator** (comment insights for YouTube channels): pick a channel and two
periods, and see how viewers' mood ("Loved it", "Meh", "Not a fan") and talking
points changed. Every number opens the real comments behind it.

The look and flow follow the approved concept in
[`design/aggregator-concept.html`](design/aggregator-concept.html): a landing
with the intro animation (`/`), then the app (`/#app`) with four step cards,
an analyzing checklist, the results and an evidence drawer.

> **Two data sources.** With `VITE_API_BASE_URL` set, the app uses the real
> backend (see "Connecting the real backend"). Without it, it uses DEMO DATA:
> numbers and comments generated locally and deterministically, labeled as demo
> data everywhere they appear, with nothing from the YouTube API.

Stack: React 19, TypeScript, Vite, Recharts, plain CSS, Roboto self-hosted with
`@fontsource/roboto`. Tests use Vitest and Testing Library. No router,
state-management or UI-kit libraries (routing is the URL hash).

## Requirements

- Node.js 20.19+ (developed on Node 24, the version in `.nvmrc` that CI and the Docker build use)
- npm 10+

## Install

```bash
cd frontend
npm install
```

## Run

```bash
npm run dev          # http://localhost:5173
```

Port 5173 matches the backend's default `CORS_ORIGINS`.

### Demo channels

Any valid handle produces a deterministic demo analysis. A first analysis takes about 20 s, so the live progress can be
checked without a backend; repeating the same request is instant, like the backend's cache. These reserved handles
reproduce each error state (they also appear as chips under the form):

| Channel | Shows |
|---|---|
| `@creatorlab` | A successful analysis |
| `@demo-not-found` | Invalid / unknown channel |
| `@demo-no-comments` | Comments unavailable |
| `@demo-quota` | Daily YouTube quota exhausted |
| `@demo-offline` | Network failure |

## Build

```bash
npm run build        # type-checks, then writes dist/
npm run preview      # serves dist/ at http://localhost:4173
```

The results dashboard (and Recharts) is lazy-loaded, so the first load is about 82 kB
gzipped.

### The GitHub Pages demo

```bash
npm run build:pages  # the same build under /YoutubeAggregation/, for https://callmeumar.github.io/YoutubeAggregation/
```

- `.github/workflows/pages.yml` builds and deploys the demo on every push to `main`. It can also be started by hand.
- The demo always runs on the mock (demo data). `vite.config.ts` fails the build if `VITE_API_BASE_URL` is set,
  whether in the environment or in a `.env*` file, and the workflow uses no secrets.
- The landing's fine print then says the demo uses sample data and links to the Docker quick start.
- Only this build uses the sub-path. Dev, tests and the Docker image stay at `/`.

## Test and check

```bash
npm test             # Vitest, single run
npm run test:watch   # watch mode
npm run lint         # ESLint
npm run typecheck    # tsc, no emit
npm run check        # all of the above + build
```

Tests cover:

- `src/Root.test.tsx`: hash routing (landing, `#app`, reload, Back), the intro, the scroll cue's focus, reduced motion.
- `src/App.test.tsx`: the step flow (collapse, Edit, validation, chips, Enter, video selection), live progress on a slow run and none on a cached one, results, the evidence drawer from every entry point, and every error state.
- `src/flow/Analyzing.test.tsx`, `src/flow/liveProgress.test.ts`: the analyzing screen. They cover the step text, nothing in the first second, the
  indeterminate-to-determinate bar with its ARIA values, the time-left rules, the stale message and the 15-second announcements.
- `src/results/*.test.ts`: the headline rules and the "What notably changed" selection.
- `src/styles/contrast.test.ts`: every text/fill colour pair in `tokens.css` meets WCAG AA in both themes.
- `src/lib/*.test.ts`, `src/mock/*.test.ts`, `src/api/*.test.ts`: validation, the mood map, the demo data, the HTTP client and error mapping.

## Project structure

```
design/           The approved concept (source of truth for look, copy and motion)
src/
  Root.tsx        Hash routing: landing (no hash) or the app (#app)
  landing/        Intro (melt, drips, colour flash), how it works, "Start analyzing"
  flow/           Sticky bar, the four step cards, the analyzing checklist with live progress (liveProgress.ts: its rules)
  results/        Headline, figures, mood charts, what changed, topics, evidence drawer
  components/     Shared pieces: buttons, chips, panel, figure tile, mood pill/bar, brand mark
  api/            Typed contract: types, AnalysisService, HTTP client, error mapping
  mock/           Deterministic DEMO DATA service (same contract as the backend)
  hooks/          useAnalysis, useComments, useVideoList, hash route, reduced motion
  lib/            Dates, formatting, validation, the mood map (labels + colours)
  styles/         Tokens from the concept (light-dark()), base rules
  dev/            #design-system page (dev server only)
```

## Connecting the real backend

Set `VITE_API_BASE_URL` to the backend's origin, for example in `.env.local`
(git-ignored; see `.env.example`):

```bash
echo 'VITE_API_BASE_URL=http://localhost:8000' > .env.local
npm run dev
```

`createAnalysisService()` (`src/api/index.ts`) then returns the HTTP service
(`src/api/httpService.ts`). Without the variable, the app keeps using the DEMO
DATA mock.

The HTTP service posts `POST /analyses` and then polls `GET /analyses/{key}`
every second, showing the backend's `step` while it waits. It maps failures
onto the UI's error codes with `fromErrorResponse` and `fromApiError`.

The backend's `CORS_ORIGINS` must include the app's origin. The default
covers `http://localhost:5173` and `:3000`.

Components never import the mock directly, except the demo-channel shortcuts in
`App.tsx`, which only appear while `service.source === 'demo'`.

## Accessibility

- Every input has a label; step errors are announced (`aria-live`), mark the field `aria-invalid` and move focus to it. Collapsed steps are `inert`.
- The evidence drawer is a modal dialog: focus is trapped inside, Esc or the backdrop closes it, and focus returns to what opened it.
- The trend chart has a **View as table** link whose rows open the same comments, so everything is reachable by keyboard.
- Mood is never shown by colour alone: bars carry their percentages, pills and keys their labels.
- Text contrast meets WCAG AA in light and dark (checked by `contrast.test.ts`); axe-core reports no violations on the landing, steps, results and drawer.
- Tap targets are 44px (invisible hit areas where the design draws smaller buttons and chips), except keyword rows and mood-bar segments (34px, as designed).
- `prefers-reduced-motion`: no melt, drips or flash on the landing, no animated bars or chart lines, no smooth scrolling. The colour flash never exceeds 3 flashes per second.

## Known limitations

- Without `VITE_API_BASE_URL` the app shows demo data only.
- Demo evidence shows video titles without links, because demo video IDs are made up. YouTube links appear only for real (`source: "youtube"`) results.
- Periods are grouped by video publish date only. Comment-date grouping is reserved in the contract but not supported yet.
- No URL state yet: an analysis can't be shared by link.
