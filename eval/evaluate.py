"""Score the sentiment model and VADER against your hand labels.

    pip install -r requirements-eval.txt
    python eval/evaluate.py                     # reads eval/labels.csv, prints Markdown
    python eval/evaluate.py --update-readme     # also writes the results into README.md

Reports accuracy, per-class precision and recall, and a confusion matrix for
each. Both see the same cleaned text. Rows with an empty `label` are skipped.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.analysis import MODEL_VERSION, CommentText, label_comments  # noqa: E402
from backend.analysis.evaluation import (  # noqa: E402
    evaluate,
    format_report,
    read_label_csv,
    replace_readme_block,
    vader_labels,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--labels", type=Path, default=Path("eval/labels.csv"))
    parser.add_argument("--update-readme", action="store_true", help="write the results into README.md")
    args = parser.parse_args(argv)

    rows, unlabeled = read_label_csv(args.labels)
    if not rows:
        print(f"No hand labels in {args.labels} yet ({unlabeled} rows unlabeled).", file=sys.stderr)
        return 1
    gold = [r.label for r in rows]
    model = [c.label for c in label_comments([CommentText(r.id, r.text) for r in rows])]
    vader = vader_labels([r.text for r in rows])

    results = "\n\n".join(
        [
            f"Run on {date.today().isoformat()}: {len(rows)} hand-labeled comments"
            + (f" ({unlabeled} unlabeled rows skipped)" if unlabeled else "")
            + ".",
            format_report(evaluate(f"Model ({MODEL_VERSION})", gold, model)),
            format_report(evaluate("VADER baseline", gold, vader)),
        ]
    )
    print(results)
    if args.update_readme:
        readme = ROOT / "README.md"
        readme.write_text(replace_readme_block(readme.read_text(), results))
        print(f"\nUpdated {readme}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
