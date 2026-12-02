"""Periodic checks: late closing (03:00), cutover (05:00), unpaid kitchen orders,
device offline while others online, approval reminders, printer backlog,
audit chain verification, Loyverse polling."""
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Approval, BusinessDay, Device, Order, PrintJob, Setting, Store
from .alerts import raise_alert
from .audit import verify_all
from .business_day import late_deadline, mark_unclosed_if_past_cutover

log = logging.getLogger("salma.jobs")
LOCK_ID = 727274  # advisory lock so only one process runs jobs


def check_days(db: Session, now: datetime) -> None:
    for store in db.execute(select(Store).where(Store.active.is_(True))).scalars():
        for day in db.execute(select(BusinessDay).where(BusinessDay.store_id == store.id,
                                                        BusinessDay.status == "open")).scalars().all():
            if not day.late_alerted and now >= late_deadline(store, day.business_date):
                day.late_alerted = True
                raise_alert(db, store_id=store.id, level="high", type="closing_late",
                            title_ar=f"تأخر التقفيل: {store.name_ar} لم يقفل يوم {day.business_date} حتى الآن",
                            title_en=f"Closing late: {store.name_en} has not closed {day.business_date} yet",
                            data={"business_date": str(day.business_date)},
                            group_key=f"late:{store.id}:{day.business_date}")
            if mark_unclosed_if_past_cutover(db, store, day, now):
                raise_alert(db, store_id=store.id, level="high", type="day_unclosed",
                            title_ar=f"يوم {day.business_date} في {store.name_ar} لم يُقفل وأصبح استثناء",
                            title_en=f"{store.name_en}: {day.business_date} was never closed (exception)",
                            data={"business_date": str(day.business_date)},
                            group_key=f"unclosed:{store.id}:{day.business_date}")


def check_unpaid_kitchen(db: Session, now: datetime) -> None:
    rows = db.execute(select(Order, Store).join(Store, Store.id == Order.store_id).where(
        Order.status == "in_kitchen", Order.unpaid_alerted.is_(False), Order.first_kitchen_at.isnot(None))).all()
    for order, store in rows:
        if now - order.first_kitchen_at >= timedelta(minutes=store.unpaid_kitchen_minutes):
            order.unpaid_alerted = True
            mins = int((now - order.first_kitchen_at).total_seconds() // 60)
            raise_alert(db, store_id=store.id, level="high", type="unpaid_kitchen_order",
                        title_ar=f"طلب #{order.number} في المطبخ منذ {mins} دقيقة ولم يُدفع ({order.total} درهم)",
                        title_en=f"Order #{order.number} sent to kitchen {mins} min ago and still unpaid (AED {order.total})",
                        body_ar=f"السيارة: {order.car_plate}" if order.car_plate else None,
                        data={"order_id": order.id})


def check_devices(db: Session, now: datetime) -> None:
    for store in db.execute(select(Store).where(Store.active.is_(True))).scalars():
        devs = db.execute(select(Device).where(Device.store_id == store.id, Device.status == "approved",
                                               Device.kind == "pos")).scalars().all()
        online = [d for d in devs if d.last_seen_at and now - d.last_seen_at < timedelta(minutes=2)]
        if not online:
            continue
        for d in devs:
            if d in online or d.offline_alerted or not d.last_seen_at:
                continue
            if now - d.last_seen_at > timedelta(minutes=5) and now - d.last_seen_at < timedelta(hours=12):
                d.offline_alerted = True
                raise_alert(db, store_id=store.id, level="high", type="device_offline_selective",
                            title_ar=f"الجهاز {d.name} انقطع بينما بقية أجهزة المطعم متصلة",
                            title_en=f"Device {d.name} went offline while the other store devices stayed online",
                            data={"device_id": d.id})


def check_approvals(db: Session, now: datetime) -> None:
    for a in db.execute(select(Approval).where(Approval.status == "pending", Approval.reminded.is_(False))).scalars():
        if now - a.requested_at > timedelta(minutes=15):
            a.reminded = True
            raise_alert(db, store_id=a.store_id, level="high", type="approval_waiting",
                        title_ar=f"طلب موافقة ينتظر منذ أكثر من 15 دقيقة ({a.amount} درهم)",
                        title_en=f"An approval has been waiting over 15 minutes (AED {a.amount})",
                        data={"approval_id": a.id}, group_key=f"approval_wait:{a.store_id}")


def check_printing(db: Session, now: datetime) -> None:
    stuck = db.execute(select(PrintJob).where(PrintJob.status == "queued",
                                              PrintJob.created_at < now - timedelta(minutes=2))).scalars().all()
    stores = {j.store_id for j in stuck}
    has_bridge = {d.store_id for d in db.execute(select(Device).where(Device.kind == "print_bridge",
                                                                      Device.status == "approved")).scalars()}
    for sid in stores & has_bridge:
        raise_alert(db, store_id=sid, level="operational", type="printing_stuck",
                    title_ar="طابعة المطبخ لا تستجيب: طلبات طباعة متأخرة",
                    title_en="Kitchen printer not responding: print jobs are waiting",
                    group_key=f"print_stuck:{sid}")


def check_audit(db: Session, now: datetime) -> None:
    row = db.get(Setting, "audit_verified_at")
    last = datetime.fromisoformat(row.value["at"]) if row else None
    if last and now - last < timedelta(hours=1):
        return
    for r in verify_all(db):
        if not r["ok"]:
            raise_alert(db, store_id=None, level="critical", type="audit_chain_broken",
                        title_ar=f"تم اكتشاف تلاعب في سجل التدقيق ({r['chain']} عند الحدث {r['broken_at']})",
                        title_en=f"Audit log tampering detected ({r['chain']} at event {r['broken_at']})",
                        data=r, group_key=f"audit:{r['chain']}")
    value = {"at": now.isoformat()}
    if row is None:
        db.add(Setting(key="audit_verified_at", value=value))
    else:
        row.value = value


def run_once(db: Session, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    for check in (check_days, check_unpaid_kitchen, check_devices, check_approvals, check_printing, check_audit):
        try:
            check(db, now)
            db.commit()
        except Exception:
            db.rollback()
            log.exception("job %s failed", check.__name__)
    from . import loyverse

    if loyverse.configured():
        state = db.get(Setting, "loyverse_state")
        last = datetime.fromisoformat(state.value["last_updated_at"]) if state and state.value.get("last_updated_at") else None
        if last is None or now - last >= timedelta(seconds=get_settings().loyverse_poll_seconds):
            try:
                loyverse.sync(db)
            except Exception:
                db.rollback()
                log.exception("loyverse sync failed")
        try:
            loyverse.blind_check(db)
            db.commit()
        except Exception:
            db.rollback()


def run_locked(session_factory) -> None:
    with session_factory() as db:
        got = db.execute(text("SELECT pg_try_advisory_lock(:id)"), {"id": LOCK_ID}).scalar()
        if not got:
            return
        try:
            run_once(db)
        finally:
            db.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
            db.commit()
