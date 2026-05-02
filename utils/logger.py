"""
Logging configuration for the Resale Arbitrage system.

Call :func:`setup_logging` once at application startup to configure the
root logger with sensible defaults.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path


def setup_logging(
    level: str = "INFO",
    log_file: str | Path | None = None,
    fmt: str = "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt: str = "%Y-%m-%d %H:%M:%S",
) -> logging.Logger:
    """
    Configure the root logger and return it.

    Parameters
    ----------
    level:
        Logging level string, e.g. ``"DEBUG"``, ``"INFO"``, ``"WARNING"``.
    log_file:
        Optional path to a log file.  Both file and console handlers are
        installed when provided.
    fmt:
        Log record format string.
    datefmt:
        Date format string for the formatter.

    Returns
    -------
    logging.Logger
        The configured root logger.
    """
    root = logging.getLogger()
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root.setLevel(numeric_level)

    # Remove any pre-existing handlers to avoid duplicate output
    root.handlers.clear()

    formatter = logging.Formatter(fmt=fmt, datefmt=datefmt)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    # Optional file handler
    if log_file:
        file_path = Path(log_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(file_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    # Quieten overly verbose third-party loggers
    for noisy_logger in ("urllib3", "requests", "charset_normalizer"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)

    return root
