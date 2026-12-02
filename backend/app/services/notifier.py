"""Telegram delivery for critical/high alerts and daily reports.

Telegram works on a locked phone and does not depend on the browser (NOT-01).
Sending happens in a background thread after commit, so a slow network never
blocks a cashier.
"""
import logging
import threading

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Setting

log = logging.getLogger("salma.notifier")

# Tests replace this to capture messages instead of calling Telegram.
_sent_log: list[dict] = []


def chat_ids(db: Session) -> list[str]:
    ids = [c.strip() for c in get_settings().telegram_chat_ids.split(",") if c.strip()]
    row = db.get(Setting, "telegram_chat_ids")
    if row and isinstance(row.value, dict):
        ids += [str(c).strip() for c in row.value.get("ids", []) if str(c).strip()]
    return sorted(set(ids))


def telegram_configured(db: Session) -> bool:
    return bool(get_settings().telegram_bot_token and chat_ids(db))


def _send(token: str, ids: list[str], text: str) -> None:
    for cid in ids:
        try:
            httpx.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": cid, "text": text[:4000], "disable_web_page_preview": True},
                timeout=10,
            )
        except Exception as exc:  # pragma: no cover - network
            log.warning("telegram send failed: %s", exc)


def send_telegram(db: Session, text: str) -> bool:
    """Queue a Telegram message. Returns False when Telegram is not configured."""
    settings = get_settings()
    ids = chat_ids(db)
    _sent_log.append({"text": text, "ids": ids})
    if settings.is_test or not settings.telegram_bot_token or not ids:
        return False
    threading.Thread(target=_send, args=(settings.telegram_bot_token, ids, text), daemon=True).start()
    return True
