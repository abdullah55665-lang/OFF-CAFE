"""Alerts: stored, pushed live to dashboards, and sent to Telegram when serious.

Levels: critical (immediate), high (immediate, grouped), medium and operational
(dashboard + daily digest). Identical alerts within 5 minutes are grouped.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import queue_after_commit
from ..models import Alert, Store
from .events import emit
from .notifier import send_telegram

LEVEL_ICON = {"critical": "🔴", "high": "🟠", "medium": "🟡", "operational": "⚪"}


def alert_dict(a: Alert) -> dict:
    return {
        "id": a.id, "store_id": a.store_id, "level": a.level, "type": a.type,
        "title_ar": a.title_ar, "title_en": a.title_en, "body_ar": a.body_ar, "body_en": a.body_en,
        "data": a.data, "count": a.count, "created_at": a.created_at, "last_at": a.last_at,
        "ack_by": a.ack_by, "ack_at": a.ack_at, "ack_note": a.ack_note,
    }


def raise_alert(
    db: Session,
    *,
    store_id: int | None,
    level: str,
    type: str,
    title_ar: str,
    title_en: str,
    body_ar: str | None = None,
    body_en: str | None = None,
    data: dict | None = None,
    group_key: str | None = None,
) -> Alert:
    now = datetime.now(UTC)
    if group_key:
        existing = db.execute(
            select(Alert)
            .where(Alert.group_key == group_key, Alert.ack_at.is_(None), Alert.last_at > now - timedelta(minutes=5))
            .order_by(Alert.id.desc())
        ).scalars().first()
        if existing is not None:
            existing.count += 1
            existing.last_at = now
            db.flush()
            emit(db, "alert.updated", store_id, alert_dict(existing))
            return existing
    alert = Alert(
        store_id=store_id, level=level, type=type, title_ar=title_ar, title_en=title_en,
        body_ar=body_ar, body_en=body_en, data=data or {}, group_key=group_key, created_at=now, last_at=now,
    )
    db.add(alert)
    db.flush()
    emit(db, "alert.created", store_id, alert_dict(alert))
    if level in ("critical", "high"):
        store = db.get(Store, store_id) if store_id else None
        where = f"[{store.name_ar}] " if store else ""
        text = f"{LEVEL_ICON[level]} {where}{title_ar}"
        if body_ar:
            text += f"\n{body_ar}"
        text += f"\n{get_settings().public_url}/alerts/{alert.id}"
        alert_id = alert.id

        def _deliver() -> None:
            from ..db import session_factory

            with session_factory()() as s:
                if send_telegram(s, text):
                    row = s.get(Alert, alert_id)
                    if row is not None:
                        row.telegram_sent = True
                        s.commit()

        queue_after_commit(db, _deliver)
    return alert
