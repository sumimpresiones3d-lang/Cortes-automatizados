import logging
import os
import sys
from typing import Optional

try:
    from colorama import init as colorama_init, Fore, Style
except Exception:  # pragma: no cover
    # Fallback if colorama isn't installed yet; logs will still work without colors
    class Fore:
        RESET = ""
        RED = ""
        GREEN = ""
        YELLOW = ""
        BLUE = ""
        CYAN = ""
        MAGENTA = ""
        WHITE = ""

    class Style:
        RESET_ALL = ""
        BRIGHT = ""

    def colorama_init(*_args, **_kwargs):
        return None


LEVEL_COLORS = {
    "DEBUG": Fore.CYAN,
    "INFO": Fore.GREEN,
    "WARNING": Fore.YELLOW,
    "ERROR": Fore.RED,
    "CRITICAL": Fore.MAGENTA,
}


class ColorFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        level_color = LEVEL_COLORS.get(record.levelname, "")
        reset = Style.RESET_ALL
        bright = Style.BRIGHT
        # Example: 12:34:56 INFO  main:42 - Message
        base = f"%(asctime)s %(levelname)s %(name)s:%(lineno)d - %(message)s"
        if level_color:
            fmt = f"%(asctime)s {bright}{level_color}%(levelname)s{reset} %(name)s:%(lineno)d - %(message)s"
        else:
            fmt = base
        formatter = logging.Formatter(fmt=fmt, datefmt="%H:%M:%S")
        return formatter.format(record)


_configured = False


def setup_logging(level: Optional[str] = None) -> None:
    global _configured
    if _configured:
        return

    colorama_init(autoreset=True)

    log_level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    try:
        numeric_level = getattr(logging, log_level)
    except AttributeError:
        numeric_level = logging.INFO

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ColorFormatter())

    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()
    root.addHandler(handler)

    _configured = True


def get_logger(name: Optional[str] = None) -> logging.Logger:
    return logging.getLogger(name or __name__)
