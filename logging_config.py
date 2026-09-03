"""Logging setup: console for the operator, rotating file for the record.

A prep run takes minutes and is often left unattended, so a failure needs to
be reviewable after the fact rather than only as it scrolls past. The file
handler is what makes that possible; the console handler is what makes a
run watchable while it happens.

Call setup_logging() once at process start - api.py does it on startup, and
the __main__ blocks do it for direct runs. Importing a module never
configures logging, so library use stays quiet.
"""

import logging
import logging.handlers
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "crackedit.log"

# Five files of 2MB each: enough to cover several full runs including their
# tracebacks, without letting an unattended service fill the disk.
MAX_BYTES = 2 * 1024 * 1024
BACKUP_COUNT = 5

CONSOLE_FORMAT = "%(asctime)s %(levelname)-8s %(name)-28s %(message)s"
FILE_FORMAT = (
    "%(asctime)s %(levelname)-8s %(name)-28s [%(filename)s:%(lineno)d] %(message)s"
)

# CrewAI, httpx and the embedding stack are chatty at INFO and drown out our
# own lines. They stay at WARNING unless something is actually wrong.
NOISY_LOGGERS = (
    "httpx",
    "httpcore",
    "openai",
    "urllib3",
    "chromadb",
    "sentence_transformers",
    "opentelemetry",
    "LiteLLM",
)

_configured = False


def setup_logging(level: int = logging.INFO, quiet_console: bool = False) -> Path:
    """Configure console and rotating-file logging. Returns the log path.

    Safe to call more than once; only the first call installs handlers.
    """
    global _configured
    if _configured:
        return LOG_FILE

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level)

    console = logging.StreamHandler(sys.stderr)
    console.setLevel(logging.WARNING if quiet_console else level)
    console.setFormatter(logging.Formatter(CONSOLE_FORMAT, datefmt="%H:%M:%S"))
    root.addHandler(console)

    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(logging.Formatter(FILE_FORMAT))
    root.addHandler(file_handler)

    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    _configured = True
    logging.getLogger(__name__).info("logging configured | file=%s", LOG_FILE)
    return LOG_FILE


def log_prep_error(logger: logging.Logger, exc: Exception) -> None:
    """Log a PrepError with its stage and underlying cause, not just its text.

    The stage says where in the pipeline it broke and the cause says what
    actually raised - a generic message loses both.
    """
    stage = getattr(exc, "stage", "unknown")
    cause = getattr(exc, "cause", None)
    message = getattr(exc, "message", str(exc))

    logger.error(
        "pipeline failure | stage=%s | type=%s | cause=%s | detail=%s",
        stage,
        type(exc).__name__,
        f"{type(cause).__name__}: {cause}" if cause else "none",
        message,
    )
    if cause is not None:
        logger.debug("underlying cause traceback", exc_info=cause)
