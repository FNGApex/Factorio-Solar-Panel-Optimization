"""Logging setup for the runner.

Console stays terse; the log file gets everything. Three console levels:

    (default)  warnings and the result block only
    -v         one line per phase: config, network, model size, incumbents
    -vv        adds per-phase detail and the solver's own progress
"""

from __future__ import annotations

import logging
from pathlib import Path

LOGGER = logging.getLogger("factorio_solar")

_CONSOLE_FORMAT = "%(message)s"
_FILE_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configure(verbosity: int = 0, log_file: str | Path | None = None,
              quiet: bool = False) -> logging.Logger:
    """Wire up console and optional file handlers. Returns the root logger."""
    logger = LOGGER
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    logger.propagate = False

    if quiet:
        console_level = logging.ERROR
    elif verbosity >= 2:
        console_level = logging.DEBUG
    elif verbosity == 1:
        console_level = logging.INFO
    else:
        console_level = logging.WARNING

    console = logging.StreamHandler()
    console.setLevel(console_level)
    console.setFormatter(logging.Formatter(_CONSOLE_FORMAT))
    logger.addHandler(console)

    if log_file is not None:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, mode="w", encoding="utf-8")
        # The file always gets everything, whatever the console shows.
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter(_FILE_FORMAT))
        logger.addHandler(handler)
        logger.debug("logging to %s", path.resolve())

    return logger


def get(name: str) -> logging.Logger:
    return LOGGER.getChild(name)
