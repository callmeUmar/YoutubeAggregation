"""Comment analysis: sentiment labels, keywords, and the shared `mentions` rule.

    label_comments(comments) -> [LabeledComment(id, label, confidence)]
    extract_keywords(comments) -> [KeywordHit(term, comment_ids)]
    mentions(text, term) -> bool

Importing this package never imports torch or transformers; the sentiment
model loads on the first `label_comments` call.
"""

from backend.analysis.keywords import extract_keywords, mentions
from backend.analysis.sentiment import MODEL_VERSION, label_comments
from backend.analysis.types import CommentText, KeywordHit, LabeledComment, Sentiment

__all__ = [
    "MODEL_VERSION",
    "CommentText",
    "KeywordHit",
    "LabeledComment",
    "Sentiment",
    "extract_keywords",
    "label_comments",
    "mentions",
]
