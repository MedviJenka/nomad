import logging
from dataclasses import dataclass
from functools import cache
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Literal, Optional
import logfire
from settings import Config


LogLevel = Literal["info", "warning", "error", "debug", "critical"]

LOG_DIR = Path(__file__).resolve().parents[2] / ".logs"

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


@cache
def _logfire() -> Optional[logfire.Logfire]:
    """Configured once per process, on first use; ``None`` when no token is set (file fallback)."""
    token = Config.LOGFIRE_TOKEN.get_secret_value()
    if not token:
        return None
    return logfire.configure(token=token, service_name="Drone", environment=Config.ENVIRONMENT)


@cache
def configure_logging(level: int = logging.INFO) -> None:
    """Route stdlib ``logging`` (uvicorn, httpx, openai) to Logfire, or to ``.logs/drone.log`` without a token."""
    instance = _logfire()
    if instance is not None:
        handler: logging.Handler = logfire.LogfireLoggingHandler(logfire_instance=instance)
    else:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(LOG_DIR / "drone.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


@dataclass
class Logger:

    name: str

    def fire(self, message: str, level: LogLevel = "info", **attributes: Any) -> None:
        """Log ``message`` with structured ``attributes``; pass ``_exc_info=True`` to attach the current exception."""
        configure_logging()
        instance = _logfire()
        if instance is not None:
            with instance.span(self.name):
                getattr(instance, level)(message, **attributes)
            return
        exc_info = attributes.pop("_exc_info", False)
        if attributes:
            message = f"{message} " + " ".join(f"{k}={v!r}" for k, v in attributes.items())
        getattr(logging.getLogger(self.name), level)(message, exc_info=exc_info)
