"""Smoke-test the sentiment model, with no YouTube calls and no DB.

    python -m backend.analysis                       # built-in sample comments
    python -m backend.analysis "Great video!" "The audio is awful"

The first run downloads the model (about 500 MB) into the Hugging Face cache,
so the first real analysis doesn't have to.
"""

import argparse
import logging
import time

from backend.analysis import MODEL_VERSION, CommentText, label_comments

SAMPLES = [
    "This is the best tutorial I've seen, thank you!",
    "The audio keeps cutting out around 2:15 😩",
    "Uploaded on a Tuesday.",
    "Honestly the editing has gotten so much worse.",
    "Love the new studio setup ❤️",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.analysis", description=__doc__.splitlines()[0])
    parser.add_argument("texts", nargs="*", help="comments to label (default: built-in samples)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    comments = [CommentText(id=str(i), text=t) for i, t in enumerate(args.texts or SAMPLES)]
    started = time.monotonic()
    labeled = label_comments(comments)
    print(f"{MODEL_VERSION}: {len(comments)} comments in {time.monotonic() - started:.1f}s (incl. model load)")
    for comment, item in zip(comments, labeled, strict=True):
        print(f"  {item.label:<9} {item.confidence:.2f}  {comment.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
