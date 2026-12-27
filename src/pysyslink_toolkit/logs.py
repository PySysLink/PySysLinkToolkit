"""
Log messages of the toolkit, with the same levels, topics and format as the simulation engine.

    log = get_logger("properties")
    log.debug("Converting property %s", key)

As in any Python library, nothing is configured when it is imported. The programs that use the toolkit call
configure_logging, that also sets the messages that the engine shows when it is called from the toolkit.
"""
import logging
import sys
from dataclasses import dataclass
from typing import List, Tuple

TOPICS = {
    "config": "configuration of the toolkit and paths of the models",
    "libraries": "block libraries, plugins and block palette",
    "compile": "compilation of the blocks and links",
    "properties": "evaluation and conversion of the properties of the blocks",
    "ports": "types and labels of the ports",
    "render": "information to draw the blocks and their plots",
    "run": "calls to the simulation engine",
}

_COMPONENT = "toolkit"
_ROOT_LOGGER = f"pysyslink.{_COMPONENT}"
_LEVELS = {"silent": logging.CRITICAL + 1, "error": logging.ERROR, "warning": logging.WARNING}


@dataclass(frozen=True)
class LogOptions:
    level: str = "warning"  # silent, error, warning, verbose or extra-verbose
    topics: Tuple[str, ...] = ()  # The ones with debug messages, only for verbose

    def is_topic_enabled(self, topic: str) -> bool:
        """The topics can be given as "toolkit/ports" or "ports", and "toolkit" has all of them"""
        return self.level == "extra-verbose" or (
            self.level == "verbose" and any(name in (f"{_COMPONENT}/{topic}", topic, _COMPONENT) for name in self.topics))

    def get_engine_arguments(self) -> List[str]:
        """The arguments of PySysLinkBase. The topics that are not of the toolkit are for the engine, that reports the wrong ones."""
        if self.level == "extra-verbose":
            return ["--extra-verbose"]
        if self.level != "verbose":
            return ["--log-level", self.level]
        own_topics = {_COMPONENT, *TOPICS, *(f"{_COMPONENT}/{topic}" for topic in TOPICS)}
        topics = [topic for topic in self.topics if topic not in own_topics]
        return ["--verbose", ",".join(topics)] if topics else []


_options = LogOptions()


def get_logger(topic: str) -> logging.Logger:
    return logging.getLogger(f"{_ROOT_LOGGER}.{topic}")


def get_log_options() -> LogOptions:
    return _options


class _Formatter(logging.Formatter):
    _NAMES = {logging.DEBUG: "DEBUG", logging.INFO: "INFO", logging.WARNING: "WARN", logging.ERROR: "ERROR"}
    _COLORS = {logging.DEBUG: "\033[36m", logging.INFO: "\033[32m", logging.WARNING: "\033[33m\033[1m", logging.ERROR: "\033[31m\033[1m"}

    def __init__(self, has_colors: bool):
        super().__init__(datefmt="%H:%M:%S")
        self._has_colors = has_colors

    def format(self, record: logging.LogRecord) -> str:
        level = f"{self._NAMES.get(record.levelno, record.levelname):<5}"
        if self._has_colors:
            level = f"{self._COLORS.get(record.levelno, '')}{level}\033[m"
        topic = "/".join(record.name.split(".")[1:])
        text = f"{self.formatTime(record, self.datefmt)}.{int(record.msecs):03d} {level} [{topic}] {record.getMessage()}"
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        return text


class _TopicFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno > logging.DEBUG or _options.is_topic_enabled(record.name[len(_ROOT_LOGGER) + 1:])


def configure_logging(options: LogOptions) -> None:
    """Shows the messages in the standard error, as the engine does"""
    global _options
    _options = options
    root = logging.getLogger(_ROOT_LOGGER)
    root.propagate = False
    root.setLevel(_LEVELS.get(options.level, logging.DEBUG))
    # So that the disabled topics do not even create their messages
    for topic in TOPICS:
        is_disabled = root.level == logging.DEBUG and not options.is_topic_enabled(topic)
        get_logger(topic).setLevel(logging.WARNING if is_disabled else logging.NOTSET)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(_TopicFilter())
    handler.setFormatter(_Formatter(has_colors=sys.stderr.isatty()))
    root.addHandler(handler)
