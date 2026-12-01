# Aggregator: comment insights for YouTube channels

**[Live demo](https://callmeumar.github.io/YoutubeAggregation/)**: it runs on sample data generated in your
browser, and analyzing a real channel needs the backend (see [Quick start](#quick-start-docker)).

Enter a YouTube channel and two date periods. Aggregator reads the comments on
the videos released in each period through the official YouTube Data API. It
labels each comment's mood with a sentiment model and shows what changed:

- how many comments loved the videos or weren't a fan
- likes per comment
- mood week by week
- the most notable changes
- the words people mention most

No generative AI is involved: every figure is a count of labeled comments, and
every number opens the real comments behind it.

![The Aggregator dashboard: a headline, four figure tiles, mood week by week, overall mood per period and notable changes](docs/screenshots/dashboard.png)

<sub>The dashboard with demo data, generated in the browser. No YouTube data is shown.</sub>

> Status: **prototype**. Everything works end to end against the live API,
> but the API itself has no rate limiting or authentication yet. Run it
> locally, not on the open internet.

## How it works

1. **Channel.** Enter an `@handle`, a channel URL or a `UC…` channel ID.
2. **Two periods.** Pick the periods to compare, for example last summer and the months since.
3. **Videos.** See the newest 50 videos in each period, and untick any you want to leave out.
4. **Analysis.** The backend fetches the comments, labels their mood and finds the keywords, with live progress.
5. **Results.** The page shows:
   - a one-line headline
   - figure tiles
   - the mood trend
   - overall mood per period
   - notable changes, with a real quote
   - keywords coloured by mood

   Click any number to read the comments it counts.

The repository has three parts:
- `backend/`: FastAPI and SQLAlchemy.
- `backend/analysis/`: the sentiment model and keywords.
- `frontend/`: the React dashboard, which talks to the backend over HTTP (see [`frontend/README.md`](frontend/README.md)).

## Quick start (Docker)

You need Docker with Compose v2, and a YouTube Data API v3 key (see [Getting an API key](#getting-an-api-key) below).

```bash
git clone https://github.com/callmeUmar/YoutubeAggregation.git && cd YoutubeAggregation
cp .env.example .env          # then put your key in YOUTUBE_API_KEY=
docker compose up --build -d  # returns once the backend is healthy and the dashboard has started
curl http://localhost:8000/health
# {"ok":true,"quotaUsedToday":0}
```

`docker compose logs -f` follows the logs, and `docker compose stop` stops the stack.

- Dashboard: http://localhost:5173
- API docs: http://localhost:8000/docs

**The sentiment model.** The first analysis downloads it, about 500 MB. Until
the download finishes, the "Reading the mood of comments" step stays at 0 and
shows how long ago the last update was. Later starts reuse the copy in the
`hf-cache` volume. The backend image installs CPU-only PyTorch, so no GPU
is needed. Labeling ran at about 16 comments per second in Docker on an arm64 laptop, so
an analysis of 20,000 new comments takes around 20 minutes. Comments already
labeled are never labeled again.

**The database.** SQLite lives in the `backend-data` volume. Both volumes survive
restarts and rebuilds, and `docker compose down -v` deletes them. Back the
database up before upgrading, because new migrations run on startup:

```bash
docker compose stop
mkdir -p "$HOME/aggregator-backup"
docker run --rm -v youtubeaggregation_backend-data:/data:ro -v "$HOME/aggregator-backup":/backup \
  alpine cp -a /data/. /backup/
```

The volume name is the project folder's name, lowercased, followed by
`_backend-data`, so `youtubeaggregation_backend-data` after the clone above.
`docker volume ls` shows the exact name.

**The dashboard image.** It bakes in `VITE_API_BASE_URL=http://localhost:8000`,
the address the browser uses to reach the API.

## Setting up `.env`

Copy `.env.example` to `.env`. Two settings matter for most setups:

| Variable | Default | What it does |
|---|---|---|
| `YOUTUBE_API_KEY` | *(empty)* | Your YouTube Data API v3 key. Without it, only channels and comments already stored can be analyzed. |
| `LOG_LEVEL` | `INFO` | The backend's log level: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. At `INFO`, every YouTube API call prints one line with the day's running total. `WARNING` hides those lines. |

`.env` is git-ignored. **Never commit it.** Every other setting is listed under
[Configuration](#configuration).

To watch API calls as they happen:

```bash
docker compose logs -f backend | grep "youtube call"
# INFO:     backend.youtube.quota: youtube call playlistItems.list units=1 day_total=514
```

### Getting an API key

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create or select a project.
2. Open **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.
3. Open **APIs & Services → Credentials**, then **Create credentials → API key**.
4. Paste the key into `.env`.

## Quota limits

By default, Google gives a YouTube Data API key **10,000 units per day**. The
day resets at midnight Pacific time (`America/Los_Angeles`). Every call the app
makes costs 1 unit, because it only uses `list` calls and never search, which
costs 100.

| What | Cost |
|---|---|
| Looking up a new channel | 1 unit; 0 for a channel, handle or URL resolved before |
| Listing a channel's videos | About 2 units per 50 uploads scanned, back to the earliest period start |
| Fetching comments | 1 unit per 100 comment threads, plus 1 per 100 replies for each thread with more than 5 replies |
| Repeating any of these within 24 hours | 0: stored data is reused (`CHANNEL_REFRESH_HOURS`) |
| Re-opening a finished analysis within 24 hours | 0 (`ANALYSIS_TTL_HOURS`) |

For a real example, one analysis of 58 videos with 22,569 comments used about
500 units. Running it again later cost 0.

**Limits the app enforces:**
- **Soft limit.** At `QUOTA_SOFT_LIMIT` (default **8,000**) units in a day, the
  backend stops calling YouTube, which leaves headroom on the key.
- **Analyses still finish** from the data already stored, marked "Partial data".
- **Nothing stored.** If there is no stored data for the channel and periods,
  the request fails with `QUOTA_EXHAUSTED`. The dashboard then shows when the
  quota resets.
- **Caps per request.** At most 50 videos per period
  (`MAX_VIDEOS_PER_PERIOD`) and 2,000 comment threads per video
  (`MAX_THREADS_PER_VIDEO`). The result reports every cap that was hit.

**Checking usage.** `GET /health` returns today's usage as `quotaUsedToday`.
The table `quota_usage` keeps one row per quota day. Units are recorded
*before* each call, so failed calls are counted too.

## Local development (no Docker)

Requires Python 3.11+.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt        # app + tests (no ML stack)
pip install -r requirements-analysis.txt   # sentiment model (torch, transformers), needed to run analyses
cp .env.example .env
uvicorn backend.api.main:create_app --factory --reload
```

The dashboard, in a second terminal (Node 20.19 or newer). Without `VITE_API_BASE_URL` it
runs on demo data in the browser; with it, it uses the backend:

```bash
cd frontend
npm ci
echo 'VITE_API_BASE_URL=http://localhost:8000' > .env.local   # leave out for demo data
npm run dev                                                   # http://localhost:5173
```

[`frontend/README.md`](frontend/README.md) covers the frontend's tests,
structure and design.

## Tests

```bash
pytest
ruff check backend
```

CI (`.github/workflows/ci.yml`) runs the same two commands on Python 3.12, and
`npm run check` for the frontend, on every pull request and every push to `main`.

Tests use throwaway SQLite databases. They **never** call the live YouTube API:
outbound network access is blocked in `tests/conftest.py`. A fake client
(`tests/fakes.py`) serves saved API responses from `fixtures/` and records every
call, so tests can check exactly which requests were made.

The sentiment model is never loaded in tests: `torch` and `transformers` imports
are blocked in `tests/conftest.py`, and tests use a fake labeler
(`tests/fake_labeler.py`). `pip install -r requirements-dev.txt` is enough to run them.

## Configuration

All settings are environment variables, read from `.env` (see `.env.example`).

| Variable           | Default                                         | Meaning                                                            |
|--------------------|-------------------------------------------------|--------------------------------------------------------------------|
| `YOUTUBE_API_KEY`  | *(empty)*                                       | YouTube Data API v3 key                                            |
| `DATABASE_URL`     | `sqlite:///./data/app.db`                       | SQLAlchemy URL; Docker overrides it to a path inside the volume    |
| `CORS_ORIGINS`     | `["http://localhost:5173","http://localhost:3000"]` | Browser origins allowed to call the API                        |
| `QUOTA_SOFT_LIMIT` | `8000`                                          | Above this many units in one Pacific-time day, serve cached data only |
| `CHANNEL_REFRESH_HOURS` | `24`                                       | Re-list a channel's uploads, or re-fetch a video's comments, at most this often |
| `MAX_VIDEOS_PER_PERIOD` | `50`                                       | Newest videos taken per period                                     |
| `MAX_THREADS_PER_VIDEO` | `2000`                                     | Comment threads fetched per video per request                      |
| `ANALYSIS_TTL_HOURS` | `24`                                          | A finished analysis is reused for this long; after that, the same request runs it again |
| `SENTIMENT_BATCH_SIZE` | `32`                                        | Comments per batch through the sentiment model (CPU)               |
| `LOG_LEVEL`        | `INFO`                                          | Backend log level; `INFO` prints one line per YouTube API call     |

## Repository layout

```
backend/
  api/            FastAPI app factory, routes, Pydantic schemas (camelCase JSON)
  youtube/        YouTube Data API client, quota meter, channel/video/comment sync
  db/             SQLAlchemy models, session, quota bookkeeping
  analysis/       Sentiment labels (RoBERTa, CPU), keywords + mentions(), label storage, evaluation
  config.py       Settings loaded from env / .env
  periods.py      Period model (inclusive whole days, UTC)
eval/             Hand-label sample export and model-vs-VADER evaluation scripts
fixtures/         Saved YouTube API responses and contract example payloads used by tests
tests/
frontend/         React dashboard (Vite, TypeScript); see frontend/README.md
docs/screenshots/ README images
Dockerfile, docker-compose.yml
```

## API

The full frontend contract (`/analyses`, evidence, error codes) is in
[`frontend/docs/api-contract.md`](frontend/docs/api-contract.md). Its models
and the error envelope are in `backend/api/schemas.py` and
`backend/api/errors.py`.

- `GET /videos` lists the videos an analysis of two periods would use (the
  newest 50 per period), so they can be ticked or unticked first.
- `POST /analyses` resolves the channel, then returns `202` and starts a
  background job. Unticked videos go in `excludedVideoIds`. It returns `200` if the same analysis is running or
  finished within `ANALYSIS_TTL_HOURS`.
- `GET /analyses/{key}` reports `status`, `step` and a live `progress` object
  (phase, videos done of total, comments found, comments labeled of those that
  need the model, `updatedAt`), then the result. The job writes progress at
  most every ~2 seconds, and at once on a new phase.
- `GET /analyses/{key}/comments` lists the comments behind any number on the
  dashboard.

Jobs run one at a time on a background thread (`backend/jobs/`): fetch, then
label, then keywords, then aggregate. A job still running when the server
stops is marked failed at the next start, and the same request runs it again.

Every error response is `{"error": {"code", "message", "retryAt"}}`, including
validation errors and 500s.

### `GET /health`

```json
{ "ok": true, "quotaUsedToday": 0 }
```

`quotaUsedToday` is the number of YouTube API units spent in the current
**quota day**. The quota day resets at midnight Pacific time
(`America/Los_Angeles`, DST-aware). Every API call costs 1 unit.

## Data collection

Only the official YouTube Data API v3 is used. Nothing is scraped and no
videos are downloaded.

1. **Resolve the channel** from a channel ID, `@handle` or URL
   (`/channel/UC…`, `/@handle`, `/user/name`). A channel already stored costs 0
   units. Otherwise `channels.list` is called, with `forHandle` for handles.
   `/c/` custom URLs are rejected: the API can only resolve them through search,
   which costs 100 units.
2. **List videos** from the channel's uploads playlist (`playlistItems.list`,
   50 per page, newest first). Paging stops once a page reaches videos older
   than the earliest period start. `videos.list` then gets details for the
   videos in range.
3. **Pick videos**: each period takes its 50 newest videos by publish date.
   Periods are whole days, `to` included, in UTC.
4. **Fetch comments** for each selected video. `commentThreads.list` runs with
   `order=time` and 100 per page, following `nextPageToken`. If a thread has
   more replies than the 5 included, they are fetched with
   `comments.list(parentId=…)`. Comment text is stored as `textOriginal`
   (plain text).

**Caching and refresh.** A channel's uploads are re-listed at most once every 24
hours, unless a request needs videos older than any previous sync. Each video's
comments are refreshed at most once every 24 hours. A refresh is incremental:
it stops at the first comment thread already stored.

Limitation: new replies on threads that are already stored are not picked up.

**Caps.** At most 50 videos per period and 2,000 threads per video per request.
The collection report lists every cap that was hit.

**Quota.** Every API call costs 1 unit and is logged with the day's running
total. Units are counted per Pacific-time day and committed before the call,
because failed calls cost quota too. At 8,000 units the collector stops calling
the API. It finishes with the data already stored and sets
`quotaExhausted: true` in the report.

**Comments disabled.** Such a video is skipped with `skip_reason =
"comments_disabled"` and listed in the report. It does not fail the request.

**Partial failures.** Data is committed page by page, so anything fetched
before a failure is kept. If a video's first pass is interrupted, the next pass
re-pages it fully and skips threads already stored, so no gap is left.

### Trying it against the live API

This command spends real quota: from a few units to several hundred, depending
on how many comments the videos have (about 1 unit per 100 comment threads):

```bash
python -m backend.youtube @somechannel 2026-01-01:2026-01-31 2026-02-01:2026-02-28
```

It prints the collection report as JSON.

## Analysis

Code: `backend/analysis/`. Everything is a count of labeled comments; no
generative AI is involved.

**Sentiment.** `label_comments(comments)` returns `{id, label, confidence}`
for each comment.

- **Model:** [`cardiffnlp/twitter-roberta-base-sentiment-latest`](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest)
  at a pinned revision, on CPU, in batches of 32 (`SENTIMENT_BATCH_SIZE`).
  It loads lazily, once per process. The first load downloads about 500 MB
  into the Hugging Face cache, which is a volume in Docker.
- **Label:** the argmax class: negative → criticism, neutral → neutral,
  positive → praise. Confidence is that class's softmax probability.
- **Cleaning:** removes URLs, video timestamps (`2:15`, `1:02:33`) and HTML
  entities/tags, and replaces `@mentions` with `@user`. Emojis are kept. Text
  is truncated to 512 tokens.
- **Storage:** labels go in `comment_labels` with the model version, for
  example `…sentiment-latest@3216a57+clean1`. A comment is only sent to the
  model if it has no label for the current version. Changing the model, its
  revision or the cleaning bumps the version.
- **Known limitation:** the model is English-only. Other languages are
  labeled anyway, with lower accuracy.

Check the model without YouTube or a database:

```bash
pip install -r requirements-analysis.txt
python -m backend.analysis "Great video!" "The audio keeps cutting out"
```

**Keywords.** `extract_keywords(comments)` returns `{term, commentIds}`.

- Terms are lowercase whole-word unigrams and bigrams.
- scikit-learn's English stop words are removed (vendored, so the API doesn't
  need sklearn), plus a YouTube filler list (`video`, `first`, `lol`, `like`,
  `just`, …).
- At least 5 comments must mention a term. The top 10 per period are kept.
  `count` is the number of comments that mention the term.
- `mentions(text, term)` is the single rule for "this comment mentions this
  term". It is used both to count keywords and for the evidence filter, so a
  count on the dashboard always equals the number of comments behind it.

### Evaluation

1. Export 100 random stored comments for hand-labeling. This writes
   `eval/labels.csv`, which is git-ignored because it holds real comment text:

   ```bash
   python eval/label_sample.py
   ```
2. Fill in the `label` column with `praise`, `neutral` or `criticism`. Leave a
   row blank to skip it.
3. Score the model and the VADER baseline:

   ```bash
   pip install -r requirements-eval.txt
   python eval/evaluate.py --update-readme
   ```

   This reports accuracy, per-class precision/recall and confusion matrices,
   and writes them below.

<!-- eval:start -->
_Not run yet: it needs hand labels from step 2._
<!-- eval:end -->

## Data model

| Table         | Key             | Notes |
|---------------|-----------------|-------|
| `channels`    | `id` (`UC…`)    | `handle` (lowercase, no `@`), `uploads_playlist_id`, `last_refreshed_at` and `synced_from` (for the 24-hour refresh rule) |
| `channel_aliases` | `kind`, `value` | Every handle or `/user/` name that resolved to a channel, so repeats need no API call |
| `videos`      | `id`            | `channel_id`, **`published_at`**, `comment_count`, `skip_reason` (e.g. comments disabled), `comments_fetched_at`, `comments_capped` (thread cap hit, so stored comments are partial) |
| `comments`    | `id`            | `video_id`, `parent_id` (NULL = top-level, set = reply), `text`, `author_name` (YouTube display name; NULL for comments stored before it existed), `like_count`, **`published_at`** |
| `comment_labels` | `comment_id`, `model_version` | Sentiment `label` + `confidence` per comment and model version; reused across analyses |
| `analyses`    | `key`           | Deterministic hash of channel + both periods (+ excluded videos); the periods themselves, `excluded_video_ids`, `status` (`queued`/`running`/`done`/`error`), `progress` 0–100 (internal), `step`, live progress (`phase`, `videos_done`, `videos_total`, `comments_found`, `comments_labeled`, `comments_to_label`), `error_code`, `error_message`, `result_json`, `updated_at` |
| `quota_usage` | `day`           | Units spent per Pacific-time quota day |

The comment date and the video publish date are both stored, so grouping can
switch between "when the comment was written" and "when its video was
published".

Design notes:
- YouTube's own IDs are the primary keys.
- All timestamps are timezone-aware UTC, on SQLite as well as Postgres.
- Enums are stored as `VARCHAR` with a `CHECK` constraint, not native enums.
  The same schema therefore runs on SQLite (dev) and Postgres.
- Foreign keys are enforced on SQLite too (`PRAGMA foreign_keys=ON`).

## Database migrations

The schema is managed by [Alembic](https://alembic.sqlalchemy.org/), with
hand-written migrations in `backend/db/migrations/versions/`. The app and
`python -m backend.youtube` run `upgrade head` on startup, so a new or already
versioned database needs no manual step.

```bash
alembic current        # the database's revision
alembic upgrade head   # apply pending migrations
```

The CLI uses `DATABASE_URL` (environment first, then `.env`), the same as the
app. To target another file, set it for the command:
`DATABASE_URL=sqlite:///path/to/copy.db alembic current`.

**Databases created before migrations existed** (by Stage 1 or Stage 2 code)
have tables but no `alembic_version` table. The app refuses to start on them
rather than guess their schema. Upgrade one once by hand:

```bash
cp data/app.db data/app.db.bak     # with the app stopped; check app.db-wal is empty
alembic stamp 0001_baseline        # record "this is the baseline schema"; changes no tables
alembic upgrade head               # adds channels.synced_from (if missing) and comments.author_name
```

Both added columns are nullable. Existing rows are kept, and comments get an
author the next time their video's comments are re-fetched.

Writing a migration: never use `batch_alter_table` on a table that others
reference with `ON DELETE CASCADE` while foreign keys are on (see the note in
`backend/db/migrations/env.py`). Wrap constraint names that are already final
in `op.f()`. `tests/test_migrations.py` checks that migrations and models
produce the same schema.
