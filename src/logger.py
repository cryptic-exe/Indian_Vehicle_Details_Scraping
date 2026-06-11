"""
Loguru logger configuration for the vehicle scraper.
"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger


def setup_logger(log_file: Path, level: str = "INFO") -> None:
    """
    Configure loguru with console + rotating file sinks.

    Safe to call multiple times — removes existing handlers first.
    """
    logger.remove()

    log_file.parent.mkdir(parents=True, exist_ok=True)

    fmt = (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
        "<level>{message}</level>"
    )

    logger.add(
        sys.stderr,
        level=level,
        format=fmt,
        colorize=True,
    )

    logger.add(
        str(log_file),
        level=level,
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
        rotation="10 MB",
        retention="30 days",
        compression="zip",
        encoding="utf-8",
    )

    logger.info("Logger initialised — writing to {}", log_file)


def get_logger():
    """Return the configured loguru logger instance."""
    return logger
