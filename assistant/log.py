"""The assistant's log file: ~/.local/share/nova/assistant.log (owner-only, rotated). It records what Nova heard after the wake phrase,
what it decided, how long each step took and every error with its traceback — so "it didn't work" can be answered from the log.
Speech that was NOT meant for Nova is never written, only its length, unless NOVA_ASSISTANT_DEBUG=1."""
import logging
import logging.handlers
import os
from pathlib import Path

NAME = "nova.assistant"
MAX_BYTES, BACKUPS = 1_000_000, 2


def log_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "assistant.log"


def debug_enabled() -> bool:
    return os.environ.get("NOVA_ASSISTANT_DEBUG") == "1"


def setup_logging(path: Path | None = None) -> logging.Logger:
    """Idempotent: safe to call from every entry point."""
    logger = logging.getLogger(NAME)
    if getattr(logger, "_nova_ready", False):
        return logger
    path = path or log_path()
    logger.setLevel(logging.DEBUG if debug_enabled() else logging.INFO)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.close(fd)
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(handler)
    except OSError:
        pass                                       # an unwritable log must never stop the assistant
    logger._nova_ready = True
    return logger


def get() -> logging.Logger:
    return logging.getLogger(NAME)
