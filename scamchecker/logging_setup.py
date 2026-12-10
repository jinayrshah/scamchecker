"""Logging with personal identifiers masked. Call setup_logging() once at startup."""

from __future__ import annotations

import json
import logging

from scamchecker.core.llm.masking import mask_pii


class PiiMaskingFilter(logging.Filter):
    """Masks phone numbers, UPI IDs, account, card, Aadhaar and PAN numbers in log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging crash the bot
            return True
        record.msg = mask_pii(msg)
        record.args = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            data["exc"] = mask_pii(self.formatException(record.exc_info))
        return json.dumps(data, ensure_ascii=False)


def setup_logging(level: int = logging.INFO, json_logs: bool = True) -> None:
    handler = logging.StreamHandler()
    handler.addFilter(PiiMaskingFilter())
    if json_logs:
        handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # httpx logs full request URLs, which can contain API keys in query strings.
    logging.getLogger("httpx").setLevel(logging.WARNING)
