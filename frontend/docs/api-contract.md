# Frontend ↔ backend API contract (v1)

**Status: v1, accepted by the backend (Umar), 2026-11-30.** This replaces the
earlier draft proposal. Section 7 lists what changed from it.

- The shapes are fixed in code on both sides:
  [`src/api/types.ts`](../src/api/types.ts) and
  [`src/api/errors.ts`](../src/api/errors.ts) (frontend), and
  [`backend/api/schemas.py`](../../backend/api/schemas.py) and
  [`backend/api/errors.py`](../../backend/api/errors.py) (backend). Change them
  together with this doc.
- [`fixtures/contract/`](../../fixtures/contract/) holds example payloads. The
  backend tests check that they round-trip through the models exactly.
- Also checked by backend tests: `SENTIMENTS`, `PERIOD_IDS` and
  `API_ERROR_CODES` in the TypeScript files must match the backend.
- **Implemented:** all endpoints below (`backend/api/routes/`).
  `tests/test_analyses_api.py` and `tests/test_videos_api.py` check them end
  to end, including that every keyword count equals its evidence `total`.
- Sentiment and keyword rules are decided (§6, items 2 and 6). They are
  implemented in [`backend/analysis/`](../../backend/analysis/).

Conventions:

- JSON keys are camelCase.
- Timestamps are ISO 8601 in UTC with a `Z` (`2026-11-11T18:00:00Z`).
- Dates are `YYYY-MM-DD`. A range covers whole **UTC** days, and both ends
  are included.
- IDs are YouTube's own IDs.
- The quota day resets at midnight `America/Los_Angeles`.

---

## 1. Videos in both periods: `GET /videos`

The video picker calls this before starting an analysis:

```
GET /videos?channel=@creatorlab&aStart=2026-05-16&aEnd=2026-08-13&bStart=2026-08-14&bEnd=2026-11-11
```

`channel` and the periods follow the same rules as `POST /analyses` (§2): the
same channel formats, the same date validation, and `422 INVALID_REQUEST` when
a parameter is missing or invalid.

The response is a JSON array, period A first, oldest video first within each
period. From [`fixtures/contract/videos.json`](../../fixtures/contract/videos.json):

```json
[
  { "id": "vidJun2026a", "title": "Studio tour, part 2", "publishedAt": "2026-06-07T16:00:00Z",
    "thumbnailUrl": "https://i.ytimg.com/vi/vidJun2026a/mqdefault.jpg", "period": "A" },
  { "id": "vidSep2026a", "title": "Fixing echo in any room", "publishedAt": "2026-09-17T16:00:00Z",
    "thumbnailUrl": "https://i.ytimg.com/vi/vidSep2026a/mqdefault.jpg", "period": "B" }
]
```

- **The same selection as the analysis:** the newest 50 videos per period
  (`MAX_VIDEOS_PER_PERIOD`). Both use one function, so the list and the
  analysis can't disagree.
- **Thumbnails** come from YouTube's image server (`i.ytimg.com`), derived from
  the video ID. The demo mock sends `thumbnailUrl: null` (its videos are made
  up), and the UI draws a coloured tile instead.
- **Cached:** the uploads list is refreshed at most every 24 h, so repeating
  the call costs 0 quota units.
- **Quota and errors** are the same as `POST /analyses`: `404 INVALID_CHANNEL`,
  `429 QUOTA_EXHAUSTED` with `retryAt`, `429 RATE_LIMITED`, `500 INTERNAL`.
  When the quota is used up, videos already stored are still returned. Only
  when none are stored is the answer `QUOTA_EXHAUSTED`.

## 2. Start (or reuse) an analysis: `POST /analyses`

```json
{
  "channel": "@creatorlab",
  "periodA": { "start": "2026-05-16", "end": "2026-08-13" },
  "periodB": { "start": "2026-08-14", "end": "2026-11-11" },
  "groupBy": "videoPublishedAt",
  "excludedVideoIds": ["vidJun2026a"]
}
```

**`channel`** accepts any of these:

- a `UC…` channel ID;
- an `@handle` or a bare handle (case-insensitive);
- a youtube.com URL of the form `/channel/UC…`, `/@handle` or `/user/name`.

`/c/` custom URLs are rejected with `INVALID_CHANNEL`. The API can only resolve
them through search, which costs 100 quota units.

**`groupBy`** is optional and defaults to `"videoPublishedAt"`. No other value
is accepted for now.

> **Planned after the prototype:** grouping by comment date
> (`"commentPublishedAt"`). A comment would then belong to the period it was
> *written* in, wherever its video falls. The backend already stores both
> dates. Collection would need to change, though: it currently selects videos
> by publish date. Until then, `"commentPublishedAt"` gets
> `422 INVALID_REQUEST`.

**`excludedVideoIds`** is optional (default `[]`): videos from `GET /videos`
that the viewer unticked. At most 100 IDs. They are sorted and de-duplicated,
and they're part of the analysis key, so each selection is cached separately.
Excluded videos are left out of the selection before their comments are
fetched, so they cost no quota.

**Validation.** The backend repeats the frontend's checks. A request that
fails any of them gets `422 INVALID_REQUEST`:

- `start <= end`;
- `start` is on or after `2005-04-23`;
- each period is at most 366 days long;
- the two periods do not overlap;
- `end` is no later than **tomorrow in UTC**. This lets a viewer anywhere
  (up to UTC+14) pick their own "today".

**What happens.**

1. **The channel is resolved first, before responding.** This costs 0 quota
   units if the channel is already stored and 1 unit otherwise. Every handle
   and `/user/` name that resolved once is remembered. Repeating it costs 0
   units and works even over the quota limit, including a handle the channel
   no longer uses. Errors at this step are returned directly:
   - `404 INVALID_CHANNEL`
   - `429 QUOTA_EXHAUSTED`: the channel isn't stored and the quota is used up
   - `429 RATE_LIMITED`
   - `500 INTERNAL`
2. **The key is computed.** It is a hash of the resolved channel ID, both
   periods, `groupBy` and the excluded video IDs (if any). So `@creatorlab` and
   its `UC…` ID give the same key. Treat the key as opaque.
3. **The backend responds:**

| Situation | Response |
|---|---|
| No run for this key, or the last run failed, or it finished more than 24 h ago (`ANALYSIS_TTL_HOURS`) | `202 Accepted`, a new run starts under the same key |
| A run is queued or running, or finished less than 24 h ago | `200 OK` with that run |
| A finished run saved by an older version of the app | `202 Accepted`, it runs again |

The body is an `AnalysisJob` in both cases:

```json
{ "key": "ca6139ee…", "status": "queued", "step": "Queued", "progress": null,
  "error": null, "result": null }
```

## 3. Poll: `GET /analyses/{key}`

Returns the same `AnalysisJob`. An unknown key gets `404 NOT_FOUND`.

- Poll every 1–2 s until `status` is `done` or `error`.
- `status` is one of `queued | running | done | error`.
- `step` is human-readable text for logs and debugging, e.g.
  `"Fetching comments (12 of 40 videos)"`. Don't parse it.
- `progress` is the job's live progress, or `null` while queued:

  ```jsonc
  "progress": {
    "phase": "mood",              // videos | comments | mood | keywords
    "videosDone": 42,             // comments phase: videos whose comments are read…
    "videosTotal": 42,            // …of the videos selected
    "commentsFound": 14501,       // comments collected so far
    "commentsLabeled": 6120,      // mood phase: comments labeled so far…
    "commentsToLabel": 14501,     // …of those that need the model
    "updatedAt": "2026-12-01T03:12:09Z"  // when the job last reported progress
  }
  ```

  - `phase` is the part of the job running now, or the last one reached:
    `videos` (finding videos), `comments` (reading comments and replies),
    `mood` (labeling each comment), then `keywords` (finding keywords and
    saving). A finished job stays at `keywords`.
  - Each count is `null` until the phase that sets it starts, then keeps its
    last value. `videosDone`/`videosTotal` and `commentsFound` are set from
    `comments` on. `commentsFound` updates after every page of comments, so it
    keeps moving during a long video.
  - `commentsLabeled`/`commentsToLabel` are set from `mood` on.
    `commentsToLabel` counts only the comments that need the model; comments
    labeled before are skipped. It is `0` when every comment was labeled
    before.
  - The job writes progress at most every ~2 seconds (at once on a new phase),
    never once per comment. If `updatedAt` stops changing, the job is busy on
    one long step, such as downloading the model on first use; it is not
    necessarily stuck.
  - The total number of comments is unknown until the `comments` phase ends,
    so that phase has no percentage. `mood` has one:
    `commentsLabeled / commentsToLabel`.
- A finished result saved by an older version of the app (for example,
  without `likeCount`) is reported as `status: "error"`, code `INTERNAL`,
  "This analysis was saved by an older version of the app. Run it again.". The
  next `POST` runs it again.
- `result` is set **exactly** when `status` is `done`.
- `error` is set **exactly** when `status` is `error`. A failed job is still
  an HTTP `200`; the failure is in `error` (see §5).

When `status` is `done`, `result` is an `AnalysisResult`. Abridged from
[`fixtures/contract/analysis_job_done.json`](../../fixtures/contract/analysis_job_done.json):

```jsonc
{
  "key": "ca6139ee…",
  "source": "youtube",                 // the backend always sends "youtube"; "demo" is the mock
  "channel": { "id": "UC…", "handle": "@creatorlab", "title": "Creator Lab", "url": "https://www.youtube.com/@creatorlab" },
  "groupBy": "videoPublishedAt",
  "generatedAt": "2026-11-11T18:00:00Z",
  "granularity": "week",               // "week" | "month" (30-day blocks)
  "periods": {
    "A": {
      "period": "A",
      "range": { "start": "2026-05-16", "end": "2026-08-13" },
      "videoCount": 37,                // videos whose comments were analyzed
      "videosSkipped": 3,              // e.g. comments disabled
      "commentCount": 3122,            // == praise + neutral + criticism (enforced)
      "likeCount": 12800,              // NEW: sum of likes on those comments
      "sentiment": { "praise": 1737, "neutral": 732, "criticism": 653 },
      "videoCapHit": false,            // NEW: >50 videos in range; only the newest 50 were used
      "commentCapHitVideos": 1         // NEW: videos where only the newest 2,000 threads were used
    },
    "B": { "…": "same shape" }
  },
  "trend": [
    {
      "period": "A", "index": 0,       // 0-based position within its period
      "start": "2026-05-16", "end": "2026-05-22",
      "videoCount": 3, "commentCount": 241,
      "sentiment": { "praise": 150, "neutral": 52, "criticism": 39 }
    }
  ],
  "keywords": {
    "A": [ { "term": "audio", "count": 175, "sentiment": { "praise": 90, "neutral": 40, "criticism": 45 } } ],
    "B": [ "…" ]
  },
  "quotaLimited": false                // NEW: quota soft limit hit while collecting (see Q10)
}
```

Rules, all checked by the backend models:

- **Counts, not percentages.** The frontend computes every percentage, so
  each number on screen traces back to a count of comments.
- Every `commentCount`, and every keyword `count`, equals the sum of its
  `sentiment`.
- `periods` and `keywords` always have both `A` and `B`.
- `channel.handle` is lowercase with a leading `@`, or `null`.
- `trend` is ordered by period, then `index`. Buckets carry `index`, so
  "week 3 of A" can be overlaid on "week 3 of B".
- `keywords` is ordered by highest `count` first.
- Likes per comment for a period is `likeCount / commentCount` (YouTube
  doesn't publish dislike counts, so likes are the only reaction signal).

**Coverage.** The backend caps how much it collects, to keep quota use
predictable. The result reports when a cap was hit, so the UI never implies
full coverage:

| Flag | Meaning |
|---|---|
| `videoCapHit` | More than 50 videos (`MAX_VIDEOS_PER_PERIOD`) were published in the period. Only the newest 50 were analyzed. |
| `commentCapHitVideos` | Number of videos where only the newest 2,000 comment threads (`MAX_THREADS_PER_VIDEO`) were fetched. This is stored per video, so it stays set when the comments come from the cache. |
| `quotaLimited` | The daily quota's soft limit was reached during collection. Collection then used only data already stored, so some comments may be missing or older than the usual 24 h refresh. |

When any of these is set, the dashboard shows "Partial data: video/comment limits or the
daily quota were reached."

## 4. Evidence: `GET /analyses/{key}/comments`

Query parameters (all optional, all narrowing). An invalid value gets
`422 INVALID_REQUEST`:

| Param | Example | Meaning |
|---|---|---|
| `period` | `A` | Only comments in that period |
| `sentiment` | `criticism` | Only that label |
| `keyword` | `audio` | Comments that mention the term. Uses the same matching rule as the keyword counts. |
| `videoPublishedFrom` / `videoPublishedTo` | `2026-06-06` | A trend bucket: comments on videos published in this range (both ends included) |
| `cursor` | opaque | The previous page's `nextCursor` |
| `limit` | `20` | Page size: 1–100, default 20 |

The analysis must be `done`. For an unknown key, or one that isn't finished,
the response is `404 NOT_FOUND`.

The response, abridged from
[`fixtures/contract/comment_page.json`](../../fixtures/contract/comment_page.json):

```jsonc
{
  "items": [
    {
      "id": "UgxAudio0001",
      "text": "The audio keeps cutting out around the middle.",   // plain text (textOriginal); never HTML
      "authorName": "@someone",                                 // CHANGED: may be null (see §7)
      "likeCount": 12,
      "publishedAt": "2026-06-08T14:02:11Z",
      "sentiment": "criticism",
      "period": "A",
      "isReply": false,
      "video": { "id": "vidJun2026a", "title": "…", "publishedAt": "2026-06-07T16:00:00Z", "url": "https://www.youtube.com/watch?v=vidJun2026a" },
      "url": "https://www.youtube.com/watch?v=vidJun2026a&lc=UgxAudio0001"
    }
  ],
  "total": 45,           // matches across all pages; equals the count shown on the dashboard
  "nextCursor": "…"      // null on the last page
}
```

Sort order: most liked first, then newest, then `id`. This is the same as the
mock.

## 5. Errors

Every non-2xx response has this body:

```json
{ "error": { "code": "QUOTA_EXHAUSTED", "message": "The daily YouTube API quota has been used up.", "retryAt": "2026-11-12T08:00:00Z" } }
```

A failed job uses the same three fields as its `error`, with HTTP `200` and
`status: "error"`.

- `message` is a readable English sentence and is safe to show. It never
  contains internal details; those are only logged on the server.
- `retryAt` is set only for `QUOTA_EXHAUSTED`. It is the next midnight
  Pacific time, in UTC.
- A `429` that has a `retryAt` also sends a `Retry-After` header in seconds.
  CORS exposes that header to the browser.
- All error responses carry CORS headers, including `500`s. A server error is
  therefore never mistaken for `NETWORK`.

| `code` | HTTP | When | Frontend shows |
|---|---|---|---|
| `INVALID_CHANNEL` | 404 | `GET /videos` or `POST`: input isn't a channel, the channel doesn't exist, or it's a `/c/` URL | "We couldn't find that channel" |
| `COMMENTS_UNAVAILABLE` | job error | No videos in either period, or comments are off on every selected video | "No comments to analyze" |
| `QUOTA_EXHAUSTED` | 429, or job error | `GET /videos` or `POST`: channel (or, for `/videos`, its videos) not stored and quota used up. Job: quota ran out before *any* comments were collected. | "Daily YouTube quota reached" + reset time |
| `RATE_LIMITED` | 429, or job error | YouTube is rate-limiting. Later, the API's own rate limit too. | Generic error + retry |
| `INVALID_REQUEST` | 422 (405 for a wrong method) | Body or query fails validation. The message names the field. | Generic error + retry |
| `NOT_FOUND` | 404 | Unknown route or analysis key, or evidence for an unfinished analysis | Generic error + retry |
| `INTERNAL` | 500, or job error | Anything unexpected, including YouTube 5xx | Generic error + retry |

On the frontend, `fromErrorResponse(json, status)` maps a failed response and
`fromApiError(job.error)` maps a failed job, both in `src/api/errors.ts`.

- Codes with their own UI copy keep their code.
- Every other code, including one added later, becomes `UNKNOWN`. The UI then
  shows the generic message, with the server's `message` as detail.
- `NETWORK` is client-side only. It means `fetch` itself failed.

**Backend mapping** (`backend/api/errors.py`). A failed `Analysis` row stores a
lowercase `error_code`, which maps like this:

| `analyses.error_code` | Wire `code` |
|---|---|
| `channel_not_found` | `INVALID_CHANNEL` |
| `no_videos_in_range` | `COMMENTS_UNAVAILABLE` |
| `comments_disabled_all` | `COMMENTS_UNAVAILABLE` |
| `quota_exhausted` | `QUOTA_EXHAUSTED` |
| `rate_limited` | `RATE_LIMITED` |
| `internal` | `INTERNAL` |

YouTube errors raised during `POST` map the same way. `channelNotFound` becomes
`INVALID_CHANNEL`, quota errors become `QUOTA_EXHAUSTED`, rate-limit errors
become `RATE_LIMITED`, and anything else becomes `INTERNAL`. Per-video errors
(comments disabled, video not found) never fail a request: the video is
skipped and counted in `videosSkipped`. The tables are exhaustive, so adding an
internal code without choosing its wire code fails the backend tests.

## 6. Answers to the draft's open questions

1. **Async vs sync.** Async: `POST /analyses`, then poll `GET /analyses/{key}`
   every 1–2 s.
2. **Result schema.** Adopted as proposed, plus the coverage fields above.
   The API computes the trend buckets from per-comment labels.
   - **Sentiment labels** come from `cardiffnlp/twitter-roberta-base-sentiment-latest`
     (pinned revision), run on CPU in batches.
   - The label is the argmax class: negative → `criticism`, neutral →
     `neutral`, positive → `praise`. Each label is stored per comment with its
     confidence and the model version. Only comments without a label for the
     current version are sent to the model.
   - Before labeling, the text is cleaned: URLs, video timestamps (`2:15`,
     `1:02:33`) and HTML entities/tags are removed, `@mentions` become
     `@user`, and emojis are kept. It is then truncated to the model's maximum
     length (512 tokens).
   - **Known limitation:** the model is English-only. Comments in other
     languages are labeled anyway, with lower accuracy.
3. **Channel resolution.** IDs, handles and `/channel/`, `/@`, `/user/` URLs
   are accepted, as sent. `/c/` URLs are rejected. A handle or `/user/` name
   that resolved once is stored, so repeating it needs no API call. Responses return `handle`
   **with** `@`. (The DB stores it lowercase without `@`.)
4. **Date semantics.** UTC whole days, both ends included. A video published
   at `2026-03-01T02:00Z` belongs to 2026-03-01 for every viewer.
5. **Bucket granularity.** Same as the mock: weeks when both periods are 120
   days or shorter, otherwise 30-day blocks. Blocks start at the period's
   start, and the last one may be shorter.
6. **Keywords.** `count` is the number of **comments** that mention the term,
   not the number of occurrences. Each keyword carries per-sentiment counts.
   - **Candidate terms:** lowercase whole-word unigrams and bigrams. scikit-learn's
     English stop words and a YouTube filler list (`video`, `videos`,
     `first`, `lol`, `like`, `just`, …) are removed.
   - **Selection:** at least 5 comments must mention a term. The top 10 per
     period are kept, ordered by count, then alphabetically.
   - **One rule for counts and evidence.** A single function,
     `mentions(text, term)`, decides both a keyword's count and the
     `keyword` filter on the evidence endpoint. So the count shown always
     equals the evidence `total`, and a test checks this.
7. **Replies.** Included in all counts. Each one is flagged `isReply: true`.
8. **Sampling.** Reported by `videoCapHit` and `commentCapHitVideos` per
   period. There is no random sampling: caps keep the newest videos and
   threads.
9. **Comment text.** Plain text from YouTube's `textOriginal`.
10. **Quota soft limit.** The backend returns a normal result with
    `quotaLimited: true`. It returns `QUOTA_EXHAUSTED` only when there is
    nothing to analyze: the channel isn't stored, or no comments could be
    collected at all.
11. **Error codes.** Accepted, plus `RATE_LIMITED`, `INVALID_REQUEST`,
    `NOT_FOUND` and `INTERNAL`. The UI treats all four as generic errors.
    `CHANNEL_TOO_LARGE` isn't needed: the caps above cover large channels.
12. **Base URL & CORS.** `VITE_API_BASE_URL` works. The default
    `CORS_ORIGINS` includes `http://localhost:5173`, and `Retry-After` is
    exposed.

## 7. Changes from the draft (already applied to `src/api/`)

- `GroupBy` is now only `'videoPublishedAt'`. `commentPublishedAt` is
  planned after the prototype (see §2).
- New fields:
  - `PeriodSummary.videoCapHit: boolean`
  - `PeriodSummary.commentCapHitVideos: number`
  - `AnalysisResult.quotaLimited: boolean`

  The mock always sets them to `false` / `0`.
- `CommentEvidence.authorName` is now `string | null`. Comments stored before
  the backend collected author names have none until their video is
  re-fetched. `EvidencePanel` hides the name when it is `null`.
- New types:
  - `AnalysisJob`, the poll response;
  - `ApiErrorBody`, the error body;
  - `API_ERROR_CODES`, the wire codes.
- New functions for mapping errors: `fromApiError` and `fromErrorResponse`.

**Added for the redesign (2026-11-30):**

- `GET /videos` (§1) and `AnalysisService.listVideos`, returning `VideoSummary[]`.
- `AnalysisRequest.excludedVideoIds?: string[]` (§2).
- `PeriodSummary.likeCount: number`, the sum of likes on the period's comments.
- The mock lists its made-up videos with `thumbnailUrl: null`.

**Changed for live progress (2026-12-01):**

- `AnalysisJob.progress` is now the `AnalysisProgress` object above (§3),
  instead of a 0–100 number: `phase`, `videosDone`, `videosTotal`,
  `commentsFound`, `commentsLabeled`, `commentsToLabel` and `updatedAt`.
  - `phase` and `commentsFound` moved into it from the job's top level, where
    the redesign had added them.
  - The 0–100 number is gone. It came from fixed weights per step, and nothing
    reads it any more.
- `onProgress` reports an `AnalysisUpdate`: `{ status, step, progress }`.
- The mock runs a first analysis slowly, in about 20 s, through every phase
  with live counts. Its `updatedAt` clock runs 30× faster while labeling, so
  the time-left estimate shows during that run. Repeating the same request is
  instant, like the backend's reuse.
- Backend: migration `0008` adds `videos_done`, `videos_total`,
  `comments_labeled` and `comments_to_label` to `analyses`.

## 8. Still open

- **After the prototype:** `groupBy: "commentPublishedAt"` (see §2).
