"""Sentiment labels: cardiffnlp/twitter-roberta-base-sentiment-latest on CPU.

`label_comments(comments)` returns one `LabeledComment(id, label, confidence)`
per input, in input order:

- The text is cleaned first (`cleaning.clean_text`).
- It is truncated to the model's maximum length (512 tokens).
- Comments run through the model in batches, sorted by length to minimise
  padding.
- `label` is the argmax class: negative -> criticism, neutral -> neutral,
  positive -> praise. `confidence` is that class's softmax probability.

The model is English-only. Other languages are labeled anyway, with lower
accuracy (a documented limitation).

torch and transformers are imported on the first call, never at import time,
so the API and the tests run without them. The model is loaded once per
process (a lazy, thread-safe singleton). The first load downloads about
500 MB into the Hugging Face cache (`HF_HOME`; a volume in Docker).

`MODEL_VERSION` is stored with every label. Comments already labeled under
the current version are never labeled again; changing the model, its revision
or the cleaning changes the version, so everything is relabeled.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Sequence
from typing import Any

from backend.analysis.cleaning import clean_text
from backend.analysis.types import CommentText, LabeledComment, ProgressCallback, Sentiment

log = logging.getLogger(__name__)

MODEL_NAME = "cardiffnlp/twitter-roberta-base-sentiment-latest"
MODEL_REVISION = "3216a57f2a0d9c45a2e6c20157c20c49fb4bf9c7"  # "main" as of 2026-11-30
CLEANING_VERSION = 1  # bump whenever clean_text changes
MODEL_VERSION = f"{MODEL_NAME}@{MODEL_REVISION[:7]}+clean{CLEANING_VERSION}"
DEFAULT_BATCH_SIZE = 32

LABEL_MAP: dict[str, Sentiment] = {"negative": "criticism", "neutral": "neutral", "positive": "praise"}

_lock = threading.Lock()
_model: tuple[Any, Any, Any, int] | None = None  # (torch, tokenizer, model, max_tokens)


def map_label(model_label: str) -> Sentiment:
    try:
        return LABEL_MAP[model_label.strip().lower()]
    except KeyError:
        raise ValueError(f"unexpected sentiment label from the model: {model_label!r}") from None


def load_model() -> tuple[Any, Any, Any, int]:
    """Load the model once per process; later calls return the same objects."""
    global _model
    with _lock:
        if _model is None:
            started = time.monotonic()
            import torch
            import transformers
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            transformers.logging.set_verbosity_error()  # hides the expected "pooler weights unused" warning
            tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, revision=MODEL_REVISION)
            model = AutoModelForSequenceClassification.from_pretrained(MODEL_NAME, revision=MODEL_REVISION)
            model.eval()
            max_tokens = min(tokenizer.model_max_length, model.config.max_position_embeddings - 2)
            _model = (torch, tokenizer, model, max_tokens)
            log.info("loaded %s on CPU in %.1fs (max %d tokens)", MODEL_VERSION, time.monotonic() - started, max_tokens)
        return _model


def label_comments(
    comments: Sequence[CommentText],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    on_progress: ProgressCallback | None = None,
) -> list[LabeledComment]:
    if not comments:
        return []
    torch, tokenizer, model, max_tokens = load_model()
    id2label: dict[int, str] = model.config.id2label
    texts = [clean_text(c.text) for c in comments]
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # similar lengths -> less padding
    results: list[LabeledComment | None] = [None] * len(comments)
    for start in range(0, len(order), batch_size):
        batch = order[start : start + batch_size]
        encoded = tokenizer(
            [texts[i] for i in batch], padding=True, truncation=True, max_length=max_tokens, return_tensors="pt"
        )
        with torch.inference_mode():
            probabilities = model(**encoded).logits.softmax(dim=-1)
        confidences, classes = probabilities.max(dim=-1)
        for i, label_id, confidence in zip(batch, classes.tolist(), confidences.tolist(), strict=True):
            results[i] = LabeledComment(
                id=comments[i].id, label=map_label(id2label[label_id]), confidence=round(float(confidence), 4)
            )
        if on_progress:
            on_progress(min(start + batch_size, len(order)), len(order))
    return [r for r in results if r is not None]
