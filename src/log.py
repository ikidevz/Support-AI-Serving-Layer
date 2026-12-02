"""Plain-sentence progress messages."""
import logging
import sys


def say(msg: str) -> None:
    print(msg, flush=True)


def get_logger(level: str = "INFO") -> logging.Logger:
    logging.basicConfig(stream=sys.stdout, level=level, format="%(message)s")
    return logging.getLogger("sai")
