"""Business day rules (decision D-8).

- A store's business day opens with its first activity and ends when its daily
  closing is submitted. Sales after midnight but before the closing belong to the
  evening's business date.
- If no closing by `closing_late_time` (03:00) -> "closing late" alert (jobs.py).
- At `hard_cutover_time` (05:00) a still-open day becomes "unclosed" and later
  activity opens the next business date.
"""
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import BusinessDay, Store


def now_utc() -> datetime:
    return datetime.now(UTC)


def to_local(ts: datetime) -> datetime:
    return ts.astimezone(get_settings().tz)


def cutover_deadline(store: Store, business_date: date) -> datetime:
    """The moment (UTC) after which the given business date can no longer receive activity."""
    tz = get_settings().tz
    local = datetime.combine(business_date + timedelta(days=1), store.hard_cutover_time, tzinfo=tz)
    return local.astimezone(UTC)


def late_deadline(store: Store, business_date: date) -> datetime:
    tz = get_settings().tz
    local = datetime.combine(business_date + timedelta(days=1), store.closing_late_time, tzinfo=tz)
    return local.astimezone(UTC)


def _rule_date(store: Store, ts: datetime) -> date:
    local = to_local(ts)
    shift = timedelta(hours=store.hard_cutover_time.hour, minutes=store.hard_cutover_time.minute)
    return (local - shift).date()


def current_day(db: Session, store: Store) -> BusinessDay | None:
    return db.execute(
        select(BusinessDay)
        .where(BusinessDay.store_id == store.id, BusinessDay.status == "open")
        .order_by(BusinessDay.business_date.desc())
    ).scalars().first()


def mark_unclosed_if_past_cutover(db: Session, store: Store, day: BusinessDay, at: datetime) -> bool:
    if day.status == "open" and at >= cutover_deadline(store, day.business_date):
        day.status = "unclosed"
        db.flush()
        return True
    return False


def get_or_open_day(db: Session, store: Store, at: datetime | None = None) -> BusinessDay:
    """Business day that new activity at time `at` belongs to (opens one if needed)."""
    at = at or now_utc()
    day = current_day(db, store)
    if day is not None:
        if mark_unclosed_if_past_cutover(db, store, day, at):
            from .alerts import raise_alert  # local import to avoid a cycle

            raise_alert(
                db, store_id=store.id, level="high", type="day_unclosed",
                title_ar=f"لم يتم تقفيل يوم {day.business_date} في {store.name_ar}",
                title_en=f"{store.name_en}: business day {day.business_date} was never closed",
                data={"business_date": str(day.business_date)},
                group_key=f"unclosed:{store.id}:{day.business_date}",
            )
        else:
            return day
    last = db.execute(select(func.max(BusinessDay.business_date)).where(BusinessDay.store_id == store.id)).scalar()
    candidate = _rule_date(store, at)
    business_date = max(candidate, last + timedelta(days=1)) if last else candidate
    day = BusinessDay(store_id=store.id, business_date=business_date, opened_at=at, status="open")
    try:
        with db.begin_nested():
            db.add(day)
            db.flush()
    except IntegrityError:
        # Another request opened it at the same moment.
        day = db.execute(
            select(BusinessDay).where(BusinessDay.store_id == store.id, BusinessDay.business_date == business_date)
        ).scalar_one()
    return day


def business_date_for_ts(db: Session, store: Store, ts: datetime) -> date:
    """Business date of an event that happened at `ts` (used for synced Loyverse receipts)."""
    days = db.execute(
        select(BusinessDay)
        .where(BusinessDay.store_id == store.id, BusinessDay.opened_at <= ts)
        .order_by(BusinessDay.opened_at.desc())
        .limit(1)
    ).scalars().first()
    if days is not None:
        if days.closed_at is None or ts < days.closed_at:
            if ts < cutover_deadline(store, days.business_date):
                return days.business_date
        else:
            return max(_rule_date(store, ts), days.business_date + timedelta(days=1))
    return _rule_date(store, ts)
