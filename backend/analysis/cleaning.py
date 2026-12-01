"""Comment text cleaning before sentiment labeling.

- HTML entities are decoded (`&#39;` -> `'`, `&amp;` -> `&`) and HTML tags
  (`<br>`, `<a …>`) are removed. Text is stored as YouTube's plain
  `textOriginal`, so these are rare.
- URLs and video timestamps (`2:15`, `1:02:33`) are removed. They carry no
  sentiment, and timestamps are very common in YouTube comments.
- `@mentions` become `@user`, the placeholder the model was trained with.
- Emojis are kept: the model reads them as sentiment.
- Whitespace is collapsed.

Truncation to the model's maximum length happens in the tokenizer (see
`sentiment.py`). Keyword tokenization uses the same patterns (`keywords.py`).
"""

import html
import re

URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
# 2:15, 12:05, 1:02:33. Not part of a longer token, so "10:30am" and "3:2:1:0" stay.
TIMESTAMP = re.compile(r"(?<![\w:])\d{1,2}(?::\d{2}){1,2}(?![\w:])")
# Real tags only: "<3" (a heart) and "< 5" are not tags.
HTML_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
MENTION = re.compile(r"(?<![\w@])@[\w.-]*\w")
WHITESPACE = re.compile(r"\s+")


def strip_noise(text: str) -> str:
    """Decode entities, then drop HTML tags, URLs and timestamps."""
    text = HTML_TAG.sub(" ", html.unescape(text))
    return TIMESTAMP.sub(" ", URL.sub(" ", text))


def clean_text(text: str) -> str:
    """The text the sentiment model sees."""
    return WHITESPACE.sub(" ", MENTION.sub("@user", strip_noise(text))).strip()
