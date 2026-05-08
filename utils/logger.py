"""
utils/logger.py
===============
Централизованная система логирования приложения.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback
from pathlib import Path

_FILE_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s"
_FILE_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_CONSOLE_FORMAT = (
    "%(log_color)s%(asctime)s %(levelname)-8s%(reset)s "
    "%(blue)s%(name)-25s%(reset)s %(message)s"
)
_CONSOLE_DATE_FORMAT = "%H:%M:%S"
_LOG_COLORS = {
    "DEBUG":    "white",
    "INFO":     "bold_white",
    "WARNING":  "bold_yellow",
    "ERROR":    "bold_red",
    "CRITICAL": "bold_red,bg_white",
}


class AppLogger:
    _initialized = False

    @classmethod
    def initialize(
        cls,
        log_dir: str | None = None,
        level: str = "INFO",
        max_bytes: int = 10 * 1024 * 1024,
        backup_count: int = 3,
    ) -> None:
        if cls._initialized:
            return

        numeric_level = getattr(logging, level.upper(), logging.INFO)
        root = logging.getLogger()
        root.setLevel(numeric_level)
        root.handlers.clear()
        root.addHandler(cls._make_console_handler(numeric_level))

        if log_dir:
            h = cls._make_file_handler(log_dir, max_bytes, backup_count, numeric_level)
            if h:
                root.addHandler(h)

        cls._install_excepthook()
        for noisy in ("PIL", "urllib3", "matplotlib"):
            logging.getLogger(noisy).setLevel(logging.WARNING)

        cls._initialized = True

    @staticmethod
    def _make_console_handler(level: int) -> logging.Handler:
        try:
            import colorlog
            formatter = colorlog.ColoredFormatter(
                fmt=_CONSOLE_FORMAT,
                datefmt=_CONSOLE_DATE_FORMAT,
                log_colors=_LOG_COLORS,
                reset=True,
                style="%",
            )
        except ImportError:
            formatter = logging.Formatter(
                fmt="%(asctime)s %(levelname)-8s %(name)-25s %(message)s",
                datefmt=_CONSOLE_DATE_FORMAT,
            )
        h = logging.StreamHandler(sys.stdout)
        h.setLevel(level)
        h.setFormatter(formatter)
        return h

    @staticmethod
    def _make_file_handler(
        log_dir: str, max_bytes: int, backup_count: int, level: int
    ) -> logging.Handler | None:
        try:
            log_path = Path(log_dir)
            log_path.mkdir(parents=True, exist_ok=True)
            h = logging.handlers.RotatingFileHandler(
                filename=str(log_path / "app.log"),
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            h.setLevel(level)
            h.setFormatter(logging.Formatter(fmt=_FILE_FORMAT, datefmt=_FILE_DATE_FORMAT))
            return h
        except Exception as e:
            print(f"[Logger] Не удалось создать файловый хендлер: {e}", file=sys.stderr)
            return None

    @staticmethod
    def _install_excepthook() -> None:
        _log = logging.getLogger("uncaught")

        def _excepthook(exc_type, exc_value, exc_tb):
            if issubclass(exc_type, KeyboardInterrupt):
                sys.__excepthook__(exc_type, exc_value, exc_tb)
                return
            _log.critical("Необработанное исключение:\n" + "".join(
                traceback.format_exception(exc_type, exc_value, exc_tb)
            ))

        sys.excepthook = _excepthook

    @staticmethod
    def set_level(level: str) -> None:
        numeric = getattr(logging, level.upper(), logging.INFO)
        logging.getLogger().setLevel(numeric)
        for h in logging.getLogger().handlers:
            h.setLevel(numeric)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def install_qt_message_handler() -> None:
    try:
        from PyQt6.QtCore import qInstallMessageHandler, QtMsgType
        _qt_log = logging.getLogger("Qt")

        def _handler(msg_type, context, message):
            if msg_type == QtMsgType.QtDebugMsg:
                _qt_log.debug(message)
            elif msg_type == QtMsgType.QtInfoMsg:
                _qt_log.info(message)
            elif msg_type == QtMsgType.QtWarningMsg:
                _qt_log.warning(message)
            else:
                _qt_log.error(message)

        qInstallMessageHandler(_handler)
    except Exception:
        pass