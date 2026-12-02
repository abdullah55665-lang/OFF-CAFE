"""Append-only, hash-chained audit log (one chain per store plus a global chain)."""
import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..context import Ctx
from ..models import AuditEvent, AuditHead

GENESIS = "0" * 64


def _jsonable(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(UTC)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    return value


def _canonical(payload: dict) -> str:
    return json.dumps(_jsonable(payload), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _digest(prev_hash: str, payload: dict) -> str:
    return hashlib.sha256((prev_hash + _canonical(payload)).encode()).hexdigest()


def chain_for(store_id: int | None) -> str:
    return f"store:{store_id}" if store_id else "global"


def _hash_fields(ev: AuditEvent) -> dict:
    return {
        "chain": ev.chain, "seq": ev.seq, "event_type": ev.event_type, "entity_type": ev.entity_type,
        "entity_id": ev.entity_id, "store_id": ev.store_id, "actor_user_id": ev.actor_user_id,
        "actor_name": ev.actor_name, "device_id": ev.device_id, "session_id": ev.session_id,
        "ts_utc": ev.ts_utc, "business_date": ev.business_date, "before": ev.before, "after": ev.after,
        "amount": ev.amount.quantize(Decimal("0.01")) if ev.amount is not None else None,
        "reason": ev.reason, "approval_id": ev.approval_id,
    }


def log_event(
    db: Session,
    ctx: Ctx,
    event_type: str,
    *,
    store_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    before: dict | None = None,
    after: dict | None = None,
    amount: Decimal | None = None,
    reason: str | None = None,
    approval_id: int | None = None,
    business_date: date | None = None,
) -> AuditEvent:
    chain = chain_for(store_id)
    db.execute(
        text("INSERT INTO audit_heads (chain, seq, hash) VALUES (:c, 0, :h) ON CONFLICT (chain) DO NOTHING"),
        {"c": chain, "h": GENESIS},
    )
    head = db.execute(select(AuditHead).where(AuditHead.chain == chain).with_for_update()).scalar_one()
    ev = AuditEvent(
        chain=chain,
        seq=head.seq + 1,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        store_id=store_id,
        actor_user_id=ctx.user_id,
        actor_name=ctx.user.full_name if ctx.user else "SYSTEM",
        actor_role=ctx.user.role if ctx.user else "system",
        device_id=ctx.device_id,
        session_id=ctx.session_id,
        ip=ctx.ip,
        user_agent=(ctx.user_agent or "")[:255] or None,
        ts_utc=datetime.now(UTC).replace(microsecond=0),
        business_date=business_date,
        before=_jsonable(before) if before is not None else None,
        after=_jsonable(after) if after is not None else None,
        amount=amount,
        reason=reason,
        approval_id=approval_id,
        correlation_id=ctx.correlation_id,
        prev_hash=head.hash,
    )
    ev.hash = _digest(head.hash, _hash_fields(ev))
    db.add(ev)
    head.seq = ev.seq
    head.hash = ev.hash
    db.flush()
    return ev


def verify_chain(db: Session, chain: str) -> dict:
    """Recompute every hash. Returns {'ok': bool, 'checked': n, 'broken_at': seq|None}."""
    prev = GENESIS
    expected_seq = 1
    checked = 0
    rows = db.execute(select(AuditEvent).where(AuditEvent.chain == chain).order_by(AuditEvent.seq)).scalars()
    for ev in rows:
        if ev.seq != expected_seq or ev.prev_hash != prev or _digest(prev, _hash_fields(ev)) != ev.hash:
            return {"ok": False, "checked": checked, "broken_at": ev.seq, "chain": chain}
        prev = ev.hash
        expected_seq += 1
        checked += 1
    head = db.get(AuditHead, chain)
    if head and (head.seq != checked or head.hash != prev):
        return {"ok": False, "checked": checked, "broken_at": checked + 1, "chain": chain}
    return {"ok": True, "checked": checked, "broken_at": None, "chain": chain, "head": prev}


def verify_all(db: Session) -> list[dict]:
    chains = db.execute(select(AuditHead.chain)).scalars().all()
    return [verify_chain(db, c) for c in chains]
