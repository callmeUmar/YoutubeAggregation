"""Export random comments from the DB for hand-labeling.

    python eval/label_sample.py                 # 100 comments -> eval/labels.csv
    python eval/label_sample.py --n 200 --seed 7 --out eval/labels-2.csv

Fill the `label` column with praise, neutral or criticism (blank = skip), then
run `python eval/evaluate.py`. The model's labels are deliberately not in the
file, so they can't bias you. Uses DATABASE_URL (default data/app.db).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.analysis.evaluation import sample_comments, write_label_csv  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.db.session import make_engine, make_session_factory  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("eval/labels.csv"))
    parser.add_argument("--force", action="store_true", help="overwrite an existing file (and its labels)")
    args = parser.parse_args(argv)

    engine = make_engine(get_settings().database_url)
    with make_session_factory(engine)() as session:
        comments = sample_comments(session, args.n, args.seed)
        if not comments:
            print("No comments in the database yet: run an analysis first.", file=sys.stderr)
            return 1
        try:
            write_label_csv(args.out, comments, force=args.force)
        except FileExistsError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    print(f"Wrote {len(comments)} comments to {args.out}. Fill in the 'label' column, then run eval/evaluate.py.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
