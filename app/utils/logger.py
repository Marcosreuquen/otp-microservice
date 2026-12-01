"""Application logger without filesystem side effects at import time."""

import logging
from typing import Any

_logger = logging.getLogger("otp")


def configure_logging() -> None:
    """Configure standard stderr logging unless the host already configured it."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


class Logger:
    """Compatibility wrapper around the standard library logger."""

    @staticmethod
    def info(*args: Any, sep: str = " ") -> None:
        _logger.info(sep.join(map(str, args)))

    @staticmethod
    def warning(*args: Any, sep: str = " ") -> None:
        _logger.warning(sep.join(map(str, args)))

    @staticmethod
    def error(*args: Any, sep: str = " ") -> None:
        _logger.error(sep.join(map(str, args)))

    @staticmethod
    def debug(*args: Any, sep: str = " ") -> None:
        _logger.debug(sep.join(map(str, args)))

    @staticmethod
    def get_logger() -> logging.Logger:
        return _logger
