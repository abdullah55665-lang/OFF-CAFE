"""Turn models into JSON-safe dicts. Money is always a string ("53.00"), never a float."""
from datetime import date, datetime
from decimal import Decimal

from .enums import ORDER_SOURCES


def out(value):
    if isinstance(value, Decimal):
        return format(value.quantize(Decimal("0.01")), "f")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: out(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [out(v) for v in value]
    return value


def qty_str(q: Decimal) -> str:
    return format(q.normalize(), "f")


def D(value) -> Decimal:
    """Parse money input safely (accepts str/int/Decimal; rejects floats with binary noise)."""
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, float):
        value = repr(value)
    return Decimal(str(value)).quantize(Decimal("0.01"))


def store_out(s) -> dict:
    return out({
        "id": s.id, "code": s.code, "name_ar": s.name_ar, "name_en": s.name_en, "trn": s.trn,
        "address": s.address, "receipt_prefix": s.receipt_prefix, "sales_source": s.sales_source,
        "loyverse_store_id": s.loyverse_store_id,
        "closing_late_time": s.closing_late_time.strftime("%H:%M"),
        "hard_cutover_time": s.hard_cutover_time.strftime("%H:%M"),
        "shortage_tolerance": s.shortage_tolerance, "unpaid_kitchen_minutes": s.unpaid_kitchen_minutes,
        "require_car_plate": s.require_car_plate, "cashier_discount_limit": s.cashier_discount_limit,
        "cashout_limit": s.cashout_limit, "waste_alert_limit": s.waste_alert_limit,
        "packaging_enabled": s.packaging_enabled, "active": s.active,
    })


def user_out(u, store_ids=None) -> dict:
    return {
        "id": u.id, "username": u.username, "employee_code": u.employee_code, "full_name": u.full_name,
        "phone": u.phone, "role": u.role, "is_master": u.is_master, "is_partner": u.is_partner,
        "language": u.language, "active": u.active, "totp_enabled": u.totp_enabled,
        "has_pin": bool(u.pin_hash), "has_password": bool(u.password_hash),
        "store_ids": sorted(store_ids) if store_ids is not None else [s.store_id for s in u.stores],
    }


def device_out(d) -> dict:
    return out({
        "id": d.id, "name": d.name, "kind": d.kind, "store_id": d.store_id, "owner_user_id": d.owner_user_id,
        "status": d.status, "registered_at": d.registered_at, "approved_at": d.approved_at,
        "last_seen_at": d.last_seen_at, "last_ip": d.last_ip, "user_agent": d.user_agent,
    })


def line_out(l) -> dict:
    return out({
        "id": l.id, "item_id": l.item_id, "name_ar": l.name_ar, "name_en": l.name_en, "qty": qty_str(l.qty),
        "unit_price": l.unit_price, "line_total": l.line_total, "note": l.note, "status": l.status,
        "kitchen_round_id": l.kitchen_round_id, "added_by": l.added_by, "added_at": l.added_at,
        "removed_at": l.removed_at, "waste_reason": l.waste_reason,
    })


def order_out(o, users: dict | None = None, full: bool = True) -> dict:
    users = users or {}
    d = {
        "id": o.id, "store_id": o.store_id, "business_date": o.business_date, "number": o.number,
        "source": o.source, "source_label": ORDER_SOURCES.get(o.source, (o.source, o.source)),
        "dining": o.dining, "car_plate": o.car_plate, "car_desc": o.car_desc,
        "external_order_id": o.external_order_id, "customer_name": o.customer_name, "notes": o.notes,
        "status": o.status, "pending_approval": o.pending_approval, "subtotal": o.subtotal,
        "discount": o.discount, "total": o.total, "paid_total": o.paid_total,
        "refunded_total": o.refunded_total, "waste_total": o.waste_total, "beneficiary_id": o.beneficiary_id,
        "reprint_count": o.reprint_count, "created_by": o.created_by,
        "created_by_name": users.get(o.created_by), "device_id": o.device_id, "created_at": o.created_at,
        "first_kitchen_at": o.first_kitchen_at, "paid_at": o.paid_at, "completed_at": o.completed_at,
        "cancelled_at": o.cancelled_at, "is_demo": o.is_demo,
    }
    if full:
        d["lines"] = [line_out(l) for l in o.lines]
        d["rounds"] = [{"id": r.id, "round_no": r.round_no, "status": r.status, "sent_at": r.sent_at,
                        "sent_by": r.sent_by, "status_at": r.status_at} for r in o.rounds]
        d["payments"] = [payment_out(p) for p in o.payments]
    return out(d)


def payment_out(p) -> dict:
    return out({
        "id": p.id, "order_id": p.order_id, "kind": p.kind, "method": p.method, "amount": p.amount,
        "terminal_id": p.terminal_id, "platform": p.platform, "reference": p.reference,
        "created_by": p.created_by, "device_id": p.device_id, "created_at": p.created_at,
        "approval_id": p.approval_id,
    })
