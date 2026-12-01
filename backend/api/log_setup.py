"""Server logging for the backend's own loggers (`backend.*`).

uvicorn configures only its own loggers, so without this the backend's INFO
lines, such as the one "youtube call" line per API call from
backend.youtube.quota, are dropped, and `docker compose logs` never shows them.
"""

import logging
import sys
from typing import TextIO

from uvicorn.logging import DefaultFormatter

_HANDLER_NAME = "backend-stderr"


class _StderrHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Writes to the current `sys.stderr`, so it keeps working when tests swap it out."""

    def __init__(self) -> None:
        logging.Handler.__init__(self)
        self.set_name(_HANDLER_NAME)

    @property  # type: ignore[override]
    def stream(self) -> TextIO:
        return sys.stderr


def configure_logging(level: str) -> None:
    """Print `backend.*` records at `level` and above to stderr, in uvicorn's format.

    Safe to call more than once (each app the tests build calls it): the handler is added only once.
    """
    logger = logging.getLogger("backend")
    logger.setLevel(level)
    if not any(handler.get_name() == _HANDLER_NAME for handler in logger.handlers):
        handler = _StderrHandler()
        # "INFO:     backend.youtube.quota: youtube call ...", aligned with uvicorn's own lines.
        handler.setFormatter(DefaultFormatter("%(levelprefix)s %(name)s: %(message)s", use_colors=False))
        logger.addHandler(handler)
