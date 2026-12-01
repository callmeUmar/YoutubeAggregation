"""Sentiment labeling logic with a fake model (torch is never imported)."""

import math
from contextlib import nullcontext
from typing import Any

import pytest

from backend.analysis import sentiment
from backend.analysis.sentiment import MODEL_VERSION, label_comments, map_label
from backend.analysis.types import CommentText


class _Tensor:
    """Just enough of a 2-D torch tensor for label_comments."""

    def __init__(self, rows: list[list[float]]) -> None:
        self.rows = rows

    def softmax(self, dim: int) -> "_Tensor":
        assert dim == -1
        out = []
        for row in self.rows:
            exps = [math.exp(v) for v in row]
            out.append([e / sum(exps) for e in exps])
        return _Tensor(out)

    def max(self, dim: int) -> tuple["_List", "_List"]:
        assert dim == -1
        return _List([max(r) for r in self.rows]), _List([r.index(max(r)) for r in self.rows])


class _List(list):  # type: ignore[type-arg]
    def tolist(self) -> list[Any]:
        return list(self)


class _FakeModel:
    """Logits by keyword: 'bad' -> negative, 'good' -> positive, else neutral."""

    config = type("Config", (), {"id2label": {0: "negative", 1: "neutral", 2: "positive"}})

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def __call__(self, texts: list[str]) -> Any:
        self.batches.append(texts)
        logits = [[3.0, 0.0, 0.0] if "bad" in t else [0.0, 0.0, 3.0] if "good" in t else [0.0, 1.0, 0.0] for t in texts]
        return type("Output", (), {"logits": _Tensor(logits)})


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> _FakeModel:
    fake = _FakeModel()

    def tokenizer(texts: list[str], **kwargs: Any) -> dict[str, Any]:
        assert kwargs == {"padding": True, "truncation": True, "max_length": 512, "return_tensors": "pt"}
        return {"texts": texts}

    class Model:
        config = fake.config

        def __call__(self, **encoded: Any) -> Any:
            return fake(encoded["texts"])

    torch = type("Torch", (), {"inference_mode": staticmethod(nullcontext)})
    monkeypatch.setattr(sentiment, "_model", (torch, tokenizer, Model(), 512))
    return fake


def test_labels_confidence_order_and_batches(model: _FakeModel) -> None:
    comments = [
        CommentText("1", "so good, see https://x.co"),
        CommentText("2", "bad"),
        CommentText("3", "it is at 2:15"),
        CommentText("4", ""),
    ]
    progress: list[tuple[int, int]] = []

    labeled = label_comments(comments, batch_size=2, on_progress=lambda d, t: progress.append((d, t)))

    assert [(c.id, c.label) for c in labeled] == [("1", "praise"), ("2", "criticism"), ("3", "neutral"), ("4", "neutral")]
    assert labeled[1].confidence == round(math.exp(3) / (math.exp(3) + 2), 4)
    assert all(0 <= c.confidence <= 1 for c in labeled)
    # Cleaned text, shortest first (less padding); everything is labeled, even empty text.
    assert model.batches == [["", "bad"], ["it is at", "so good, see"]]
    assert progress == [(2, 4), (4, 4)]


def test_no_comments_never_loads_the_model() -> None:
    assert label_comments([]) == []
    assert sentiment._model is None


@pytest.mark.parametrize(("model_label", "label"), [("negative", "criticism"), ("Neutral", "neutral"), ("POSITIVE", "praise")])
def test_model_labels_map_to_contract_labels(model_label: str, label: str) -> None:
    assert map_label(model_label) == label


def test_unknown_model_label_fails_loudly() -> None:
    with pytest.raises(ValueError, match="unexpected sentiment label"):
        map_label("joy")


def test_model_version_names_model_revision_and_cleaning() -> None:
    assert MODEL_VERSION == "cardiffnlp/twitter-roberta-base-sentiment-latest@3216a57+clean1"


@pytest.mark.parametrize("module", ["torch", "transformers"])
def test_the_ml_stack_cannot_be_imported_by_tests(module: str) -> None:
    with pytest.raises(ImportError, match="must not be imported by tests"):
        __import__(module)
