"""Live progress: the job's `progress` object in each phase, with the fake YouTube API and the fake labeler.

The API and labeler are wrapped to read the row the way a poll would, at the moments
that matter: listing videos, each page of comment threads, and each labeling batch.
"""

from collections.abc import Callable
from typing import Any, Self

from sqlalchemy import select

from backend.analysis.labels import Labeler
from backend.api.routes.analyses import progress_view
from backend.db.models import Analysis, AnalysisStatus
from backend.jobs.pipeline import Progress
from tests.test_analyses_api import BODY, Harness, h, run  # noqa: F401  (h is a fixture)

Snapshot = dict[str, Any] | None


def poll(h: Harness) -> Snapshot:
    """What GET /analyses/{key} would show as `progress` for the running job right now."""
    with h.sessions() as s:
        row = s.scalars(select(Analysis).where(Analysis.status == AnalysisStatus.running)).one()
        view = progress_view(row)
        return None if view is None else view.model_dump(mode="json", by_alias=True)


def watch_api(h: Harness, seen: list[tuple[str, str | None, str | None, Snapshot]]) -> None:
    real: Callable[..., dict[str, Any]] = h.api.list

    def spying(resource: str, **params: Any) -> dict[str, Any]:
        if resource in ("playlistItems", "commentThreads"):  # channels.list runs before the job exists
            seen.append((resource, params.get("videoId"), params.get("pageToken"), poll(h)))
        return real(resource, **params)

    h.api.list = spying  # type: ignore[method-assign]


def watch_labeler(h: Harness, seen: list[Snapshot]) -> None:
    working = h.labeler

    def spying(comments: Any, *, on_progress: Any = None) -> Any:
        def batch_done(done: int, total: int) -> None:
            on_progress(done, total)
            seen.append(poll(h))

        seen.append(poll(h))
        return working.label(comments, on_progress=batch_done if on_progress else None)

    h.labeler = Labeler(version=working.version, label=spying)


def test_progress_in_each_phase(h: Harness) -> None:
    api_seen: list[tuple[str, str | None, str | None, Snapshot]] = []
    mood_seen: list[Snapshot] = []
    watch_api(h, api_seen)
    watch_labeler(h, mood_seen)
    h.progress_interval = 0  # write every update, so each step is visible
    client = h.client()

    started = client.post("/analyses", json=BODY).json()
    job = client.get(f"/analyses/{started['key']}").json()
    total = sum(job["result"]["periods"][p]["commentCount"] for p in ("A", "B"))

    assert started["progress"] is None  # queued: no phase yet

    # Videos: the phase, no counts yet.
    listing = [snap for resource, _, _, snap in api_seen if resource == "playlistItems"]
    assert listing and all(snap is not None and snap["phase"] == "videos" for snap in listing)
    assert {k: v for k, v in listing[0].items() if k not in ("phase", "updatedAt")} == {  # type: ignore[union-attr]
        "videosDone": None,
        "videosTotal": None,
        "commentsFound": None,
        "commentsLabeled": None,
        "commentsToLabel": None,
    }

    # Comments: videos done of the 3 selected, and a live count that also moves between pages of one video.
    pages = [(video, token, snap) for resource, video, token, snap in api_seen if resource == "commentThreads"]
    assert pages and all(snap is not None and snap["phase"] == "comments" for _, _, snap in pages)
    assert {snap["videosTotal"] for _, _, snap in pages} == {3}  # type: ignore[index]
    done = [snap["videosDone"] for _, _, snap in pages]  # type: ignore[index]
    found = [snap["commentsFound"] for _, _, snap in pages]  # type: ignore[index]
    assert done == sorted(done) and done[0] == 0 and found == sorted(found)
    first, second = (snap for video, _, snap in pages if video == "vidFeb2026a")
    assert second["videosDone"] == first["videosDone"]  # type: ignore[index]  # same video, next page...
    assert second["commentsFound"] > first["commentsFound"]  # type: ignore[index]  # ...more comments

    # Mood: comments labeled of those that need the model (all of them on a first run).
    assert mood_seen and all(snap is not None and snap["phase"] == "mood" for snap in mood_seen)
    assert {(s["commentsFound"], s["commentsToLabel"]) for s in mood_seen} == {(total, total)}  # type: ignore[index]
    labeled = [snap["commentsLabeled"] for snap in mood_seen]  # type: ignore[index]
    assert labeled[0] == 0 and labeled[-1] == total and labeled == sorted(labeled) and len(set(labeled)) > 2

    # Done: the last phase, with every count final.
    assert {k: v for k, v in job["progress"].items() if k != "updatedAt"} == {
        "phase": "keywords",
        "videosDone": 3,
        "videosTotal": 3,
        "commentsFound": total,
        "commentsLabeled": total,
        "commentsToLabel": total,
    }
    stamps = [snap["updatedAt"] for snap in (*listing, *(s for _, _, s in pages), *mood_seen)]  # type: ignore[index]
    assert stamps == sorted(stamps) and stamps[-1] <= job["progress"]["updatedAt"]


def test_comments_labeled_before_are_not_counted_and_cost_no_youtube_calls(h: Harness) -> None:
    client = h.client()
    run(client)
    calls = len(h.api.calls)
    labeled = list(h.labeler.label.labeled)  # type: ignore[attr-defined]

    # The same comments under a new key: unticking the video with comments off changes the key only.
    job = run(client, {**BODY, "excludedVideoIds": ["vidJan2026a"]})

    assert job["status"] == "done"
    assert (job["progress"]["commentsToLabel"], job["progress"]["commentsLabeled"]) == (0, 0)
    assert job["progress"]["commentsFound"] > 0
    assert len(h.api.calls) == calls  # uploads and comments were fresh
    assert h.labeler.label.labeled == labeled  # type: ignore[attr-defined]  # the model was not called


class _Sessions:
    """A session factory that records the values of each progress UPDATE."""

    def __init__(self) -> None:
        self.writes: list[dict[str, Any]] = []

    def __call__(self) -> Self:
        return self

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, statement: Any) -> None:
        self.writes.append(dict(statement.compile().params))

    def commit(self) -> None:
        pass


class _Runner:
    def check(self) -> None:
        pass


def test_progress_is_written_at_most_every_interval_and_at_once_on_a_new_phase() -> None:
    sessions, now = _Sessions(), [0.0]
    progress = Progress(sessions, "k", _Runner(), interval=2.0, clock=lambda: now[0])  # type: ignore[arg-type]

    progress(phase="mood", comments_labeled=0, comments_to_label=100)  # a new phase: written at once
    for t, done in ((0.5, 32), (1.9, 64)):
        now[0] = t
        progress(comments_labeled=done)  # batches inside the interval: held back
        assert not progress.due()
    now[0] = 2.0
    progress(comments_labeled=96)  # the interval has passed: written, with everything so far
    now[0] = 2.1
    progress(comments_labeled=100, phase="keywords")  # a new phase: at once, even inside the interval
    now[0] = 9.0
    progress(phase="keywords")  # nothing changed: no write
    now[0] = 9.1
    progress(step="Saving results", force=True)  # forced: at once

    assert [(w["phase"], w["comments_labeled"], w.get("step")) for w in sessions.writes] == [
        ("mood", 0, None),
        ("mood", 96, None),
        ("keywords", 100, None),
        ("keywords", 100, "Saving results"),
    ]
    assert all(w["status"] == AnalysisStatus.running and w["updated_at"] for w in sessions.writes)
