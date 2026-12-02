"""Phase 0 tripwire: read-only Loyverse sync and alerts (section 5.4).

Alerts on: every refund, every cancelled receipt, receipt-number gaps per POS
prefix, sales made under the Owner login, large discounts, shift cash shortages
and large pay-outs. Never writes to Loyverse.
"""
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import SYSTEM
from ..models import ExtReceipt, ExtRef, Setting, Store
from ..serialize import D
from .alerts import raise_alert
from .audit import log_event
from .business_day import business_date_for_ts, to_local

log = logging.getLogger("salma.loyverse")

DISCOUNT_ALERT = Decimal("10")
PAYOUT_ALERT = Decimal("100")

# Tests inject an httpx transport here.
transport: httpx.BaseTransport | None = None


def client() -> httpx.Client:
    s = get_settings()
    return httpx.Client(base_url=s.loyverse_base_url, headers={"Authorization": f"Bearer {s.loyverse_token}"},
                        timeout=30, transport=transport)


def configured() -> bool:
    return bool(get_settings().loyverse_token)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _paged(c: httpx.Client, path: str, key: str, params: dict) -> list[dict]:
    items: list[dict] = []
    cursor = None
    for _ in range(200):
        p = dict(params, limit=250)
        if cursor:
            p["cursor"] = cursor
        r = c.get(path, params=p)
        r.raise_for_status()
        body = r.json()
        items += body.get(key, [])
        cursor = body.get("cursor")
        if not cursor:
            break
    return items


def _state(db: Session) -> dict:
    row = db.get(Setting, "loyverse_state")
    return dict(row.value) if row else {}


def _save_state(db: Session, state: dict) -> None:
    row = db.get(Setting, "loyverse_state")
    if row is None:
        db.add(Setting(key="loyverse_state", value=state))
    else:
        row.value = state


def sync_refs(db: Session, c: httpx.Client) -> None:
    for kind, path, key in (("store", "/stores", "stores"), ("employee", "/employees", "employees"),
                            ("pos_device", "/pos_devices", "pos_devices"),
                            ("payment_type", "/payment_types", "payment_types")):
        try:
            rows = _paged(c, path, key, {})
        except httpx.HTTPError as exc:
            log.warning("loyverse %s sync failed: %s", kind, exc)
            continue
        for row in rows:
            ref = db.execute(select(ExtRef).where(ExtRef.kind == kind, ExtRef.ext_id == row["id"])).scalar_one_or_none()
            if ref is None:
                ref = ExtRef(kind=kind, ext_id=row["id"])
                db.add(ref)
            ref.name = row.get("name")
            ref.data = row
            ref.synced_at = datetime.now(UTC)
    db.flush()


def _ref_name(db: Session, kind: str, ext_id: str | None) -> str | None:
    if not ext_id:
        return None
    ref = db.execute(select(ExtRef).where(ExtRef.kind == kind, ExtRef.ext_id == ext_id)).scalar_one_or_none()
    return ref.name if ref else None


def _is_owner_employee(db: Session, ext_id: str | None, name: str | None) -> bool:
    if ext_id:
        ref = db.execute(select(ExtRef).where(ExtRef.kind == "employee", ExtRef.ext_id == ext_id)).scalar_one_or_none()
        if ref and (ref.data or {}).get("is_owner"):
            return True
    return (name or "").strip().lower() == "owner"


def _money_by_type(payments: list[dict]) -> tuple[Decimal, Decimal, Decimal]:
    cash = card = other = Decimal("0")
    for p in payments or []:
        amt = D(p.get("money_amount") or 0)
        ptype = (p.get("type") or "").upper()
        name = (p.get("name") or "").lower()
        if ptype == "CASH":
            cash += amt
        elif any(k in name for k in ("talabat", "noon", "beanz", "طلبات", "نون")):
            other += amt
        else:
            card += amt
    return cash, card, other


def upsert_receipt(db: Session, data: dict) -> ExtReceipt:
    number = data["receipt_number"]
    rec = db.execute(select(ExtReceipt).where(ExtReceipt.receipt_number == number)).scalar_one_or_none()
    is_new = rec is None
    was_cancelled = bool(rec and rec.cancelled_at)
    store = db.execute(select(Store).where(Store.loyverse_store_id == data.get("store_id"))).scalar_one_or_none() \
        if data.get("store_id") else None
    if rec is None:
        rec = ExtReceipt(receipt_number=number, alerted={})
    with db.no_autoflush:
        _fill_receipt(db, rec, data, store, number)
    db.add(rec)
    db.flush()
    _receipt_alerts(db, rec, is_new, was_cancelled)
    return rec


def _fill_receipt(db: Session, rec: ExtReceipt, data: dict, store: Store | None, number: str) -> None:
    prefix, _, seq = number.partition("-")
    rec.device_prefix = prefix if seq else None
    rec.seq_no = int(seq) if seq.isdigit() else None
    rec.store_id = store.id if store else None
    rec.ext_store_id = data.get("store_id")
    rec.pos_device_id = data.get("pos_device_id")
    rec.employee_id = data.get("employee_id")
    rec.employee_name = _ref_name(db, "employee", data.get("employee_id")) or rec.employee_name
    rec.receipt_type = (data.get("receipt_type") or "SALE").upper()
    rec.refund_for = data.get("refund_for")
    rec.receipt_date = _parse_ts(data.get("receipt_date") or data.get("created_at"))
    rec.cancelled_at = _parse_ts(data.get("cancelled_at"))
    rec.total = D(data.get("total_money") or 0)
    rec.discount = D(data.get("total_discount") or 0)
    rec.tax = D(data.get("total_tax") or 0)
    rec.cash_amount, rec.card_amount, rec.other_amount = _money_by_type(data.get("payments") or [])
    rec.payments = data.get("payments") or []
    rec.line_items = [{"name": li.get("item_name"), "variant": li.get("variant_name"), "qty": li.get("quantity"),
                       "total": li.get("total_money")} for li in (data.get("line_items") or [])]
    rec.dining_option = data.get("dining_option")
    rec.business_date = business_date_for_ts(db, store, rec.receipt_date) if store else to_local(rec.receipt_date).date()
    rec.synced_at = datetime.now(UTC)


def _desc(db: Session, rec: ExtReceipt) -> tuple[str, str]:
    device = _ref_name(db, "pos_device", rec.pos_device_id) or rec.device_prefix or "?"
    when = to_local(rec.receipt_date).strftime("%Y-%m-%d %H:%M")
    items = ", ".join(f"{li.get('qty')}x {li.get('name')}" for li in rec.line_items[:6])
    ar = f"الفاتورة {rec.receipt_number} — {rec.total} درهم\nالموظف: {rec.employee_name or '?'} — الجهاز: {device} — {when}\n{items}"
    en = f"Receipt {rec.receipt_number} — AED {rec.total}\nEmployee: {rec.employee_name or '?'} — device: {device} — {when}\n{items}"
    return ar, en


def _receipt_alerts(db: Session, rec: ExtReceipt, is_new: bool, was_cancelled: bool) -> None:
    alerted = dict(rec.alerted or {})
    body_ar, body_en = _desc(db, rec)
    data = {"receipt_number": rec.receipt_number, "source": "loyverse"}
    if rec.receipt_type == "REFUND" and not alerted.get("refund"):
        raise_alert(db, store_id=rec.store_id, level="critical", type="loyverse_refund",
                    title_ar=f"مرتجع في Loyverse: {rec.total} درهم (للفاتورة {rec.refund_for or '?'})",
                    title_en=f"Refund in Loyverse: AED {rec.total} (for receipt {rec.refund_for or '?'})",
                    body_ar=body_ar, body_en=body_en, data=data)
        alerted["refund"] = True
    if rec.cancelled_at and not was_cancelled and not alerted.get("cancelled"):
        raise_alert(db, store_id=rec.store_id, level="critical", type="loyverse_cancelled",
                    title_ar=f"فاتورة ملغاة في Loyverse: {rec.receipt_number} — {rec.total} درهم",
                    title_en=f"Receipt cancelled in Loyverse: {rec.receipt_number} — AED {rec.total}",
                    body_ar=body_ar, body_en=body_en, data=data)
        alerted["cancelled"] = True
    if rec.receipt_type == "SALE" and _is_owner_employee(db, rec.employee_id, rec.employee_name) and not alerted.get("owner"):
        raise_alert(db, store_id=rec.store_id, level="critical", type="loyverse_owner_login",
                    title_ar="بيع باسم حساب المالك (Owner) على جهاز البيع",
                    title_en="Sale made under the Owner login on a POS device",
                    body_ar=body_ar, body_en=body_en, data=data,
                    group_key=f"lv_owner:{rec.store_id}:{to_local(rec.receipt_date):%Y%m%d%H}")
        alerted["owner"] = True
    if rec.discount >= DISCOUNT_ALERT and not alerted.get("discount"):
        raise_alert(db, store_id=rec.store_id, level="medium", type="loyverse_discount",
                    title_ar=f"خصم {rec.discount} درهم على فاتورة Loyverse {rec.receipt_number}",
                    title_en=f"Discount AED {rec.discount} on Loyverse receipt {rec.receipt_number}",
                    body_ar=body_ar, body_en=body_en, data=data)
        alerted["discount"] = True
    rec.alerted = alerted


def check_gaps(db: Session, older_than_minutes: int = 15) -> list[str]:
    """Missing receipt numbers per POS prefix in the last 2 days (ignoring the newest 15 minutes)."""
    since = datetime.now(UTC) - timedelta(days=2)
    cutoff = datetime.now(UTC) - timedelta(minutes=older_than_minutes)
    rows = db.execute(select(ExtReceipt.device_prefix, ExtReceipt.seq_no, ExtReceipt.receipt_date, ExtReceipt.store_id)
                      .where(ExtReceipt.receipt_date >= since, ExtReceipt.seq_no.isnot(None))).all()
    by_prefix: dict[str, list] = {}
    for prefix, seq, ts, store_id in rows:
        by_prefix.setdefault(prefix, []).append((seq, ts, store_id))
    state_row = db.get(Setting, "loyverse_gaps")
    seen = set((state_row.value or {}).get("alerted", [])) if state_row else set()
    missing_all = []
    for prefix, items in by_prefix.items():
        items.sort()
        nums = {i[0] for i in items}
        for (a, _, _), (b, ts_b, store_id) in zip(items, items[1:], strict=False):
            if b - a > 1 and ts_b <= cutoff:
                for n in range(a + 1, min(b, a + 50)):
                    key = f"{prefix}-{n}"
                    if n in nums or key in seen:
                        continue
                    seen.add(key)
                    missing_all.append(key)
                    raise_alert(db, store_id=store_id, level="critical", type="loyverse_gap",
                                title_ar=f"رقم فاتورة مفقود في Loyverse: {key}",
                                title_en=f"Missing receipt number in Loyverse: {key}",
                                body_ar="رقم فاتورة لم يصل للنظام. قد يكون جهازاً غير متصل أو فاتورة محذوفة.",
                                body_en="A receipt number never reached SALMA (device offline or receipt removed).",
                                data={"receipt_number": key}, group_key=f"lv_gap:{prefix}")
    value = {"alerted": sorted(seen)[-2000:]}
    if state_row is None:
        db.add(Setting(key="loyverse_gaps", value=value))
    else:
        state_row.value = value
    return missing_all


def sync_shifts(db: Session, c: httpx.Client, since: datetime) -> None:
    try:
        shifts = _paged(c, "/shifts", "shifts", {"created_at_min": since.isoformat().replace("+00:00", "Z")})
    except httpx.HTTPError as exc:
        log.warning("loyverse shift sync failed: %s", exc)
        return
    for sh in shifts:
        ref = db.execute(select(ExtRef).where(ExtRef.kind == "shift", ExtRef.ext_id == sh["id"])).scalar_one_or_none()
        first = ref is None
        if first:
            ref = ExtRef(kind="shift", ext_id=sh["id"], data={})
            db.add(ref)
        prev = dict(ref.data or {})
        ref.data = sh | {"_alerted": prev.get("_alerted", {})}
        ref.name = sh.get("pos_device_id")
        store = db.execute(select(Store).where(Store.loyverse_store_id == sh.get("store_id"))).scalar_one_or_none()
        alerted = dict(ref.data.get("_alerted", {}))
        for mv in sh.get("cash_movements", []) or []:
            key = f"mv:{mv.get('created_at')}:{mv.get('money_amount')}"
            if (mv.get("type") or "").upper() == "PAY_OUT" and D(mv.get("money_amount") or 0) >= PAYOUT_ALERT and key not in alerted:
                raise_alert(db, store_id=store.id if store else None, level="high", type="loyverse_payout",
                            title_ar=f"سحب نقدي (Pay out) في Loyverse: {mv.get('money_amount')} درهم",
                            title_en=f"Pay out in Loyverse: AED {mv.get('money_amount')}",
                            body_ar=f"التعليق: {mv.get('comment') or '-'}", data={"shift_id": sh["id"]})
                alerted[key] = True
        if sh.get("closed_at") and "diff" not in alerted:
            expected = D(sh.get("expected_cash") or 0)
            actual = D(sh.get("actual_cash") or 0)
            if actual - expected < -(store.shortage_tolerance if store else Decimal("5")):
                raise_alert(db, store_id=store.id if store else None, level="high", type="loyverse_shift_short",
                            title_ar=f"وردية Loyverse أُغلقت بعجز {expected - actual} درهم",
                            title_en=f"Loyverse shift closed short by AED {expected - actual}",
                            data={"shift_id": sh["id"]})
            alerted["diff"] = True
        ref.data = sh | {"_alerted": alerted}
        ref.synced_at = datetime.now(UTC)


def sync(db: Session, full_days: int | None = None) -> dict:
    """Poll receipts updated since the last sync (with overlap). Returns a summary."""
    if not configured():
        return {"ok": False, "reason": "not_configured"}
    state = _state(db)
    now = datetime.now(UTC)
    if full_days:
        since = now - timedelta(days=full_days)
    else:
        last = _parse_ts(state.get("last_updated_at"))
        since = (last - timedelta(minutes=10)) if last else now - timedelta(days=1)
    with client() as c:
        if full_days or not state.get("refs_at") or now - _parse_ts(state["refs_at"]) > timedelta(hours=6):
            sync_refs(db, c)
            state["refs_at"] = now.isoformat()
        receipts = _paged(c, "/receipts", "receipts", {"updated_at_min": since.isoformat().replace("+00:00", "Z")})
        for r in receipts:
            upsert_receipt(db, r)
        sync_shifts(db, c, since - timedelta(days=1))
    gaps = check_gaps(db)
    state["last_updated_at"] = now.isoformat()
    state["last_ok_at"] = now.isoformat()
    state["last_count"] = len(receipts)
    _save_state(db, state)
    log_event(db, SYSTEM, "loyverse.sync", after={"receipts": len(receipts), "gaps": len(gaps)})
    db.commit()
    return {"ok": True, "receipts": len(receipts), "gaps": gaps}


def blind_check(db: Session, max_minutes: int = 15) -> None:
    """TRP-04: if sync is behind, say so instead of staying silent."""
    if not configured():
        return
    state = _state(db)
    last_ok = _parse_ts(state.get("last_ok_at"))
    if last_ok is None or datetime.now(UTC) - last_ok > timedelta(minutes=max_minutes):
        raise_alert(db, store_id=None, level="critical", type="monitoring_blind",
                    title_ar="مراقبة Loyverse متوقفة: لم تتم المزامنة منذ مدة",
                    title_en="Loyverse monitoring is blind: no successful sync recently",
                    data={"last_ok_at": state.get("last_ok_at")}, group_key="monitoring_blind")
