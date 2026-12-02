"""Request dependencies: resolve device, session and user for every call."""
from datetime import UTC, datetime, timedelta

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .context import Ctx
from .db import get_db
from .errors import fail
from .models import AuthSession, Device, User
from .security import token_digest


def _client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def resolve_device(db: Session, token: str | None) -> Device | None:
    if not token:
        return None
    return db.execute(select(Device).where(Device.token_hash == token_digest(token))).scalar_one_or_none()


def get_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    now = datetime.now(UTC)
    settings = get_settings()
    ctx = Ctx(user=None, ip=_client_ip(request), user_agent=request.headers.get("user-agent"),
              correlation_id=request.headers.get("x-request-id"))
    device = resolve_device(db, request.headers.get("x-device-token"))
    if device is not None:
        ctx.device = device
        if not device.last_seen_at or now - device.last_seen_at > timedelta(seconds=20):
            device.last_seen_at = now
            device.last_ip = ctx.ip
            device.offline_alerted = False
            db.commit()
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        sess = db.execute(select(AuthSession).where(AuthSession.token_hash == token_digest(token))).scalar_one_or_none()
        if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
            raise fail(401, "session_expired", "انتهت الجلسة، سجّل الدخول من جديد", "Session expired, sign in again")
        if device is not None and sess.device_id is not None and sess.device_id != device.id:
            raise fail(401, "device_mismatch", "هذه الجلسة تخص جهازاً آخر", "This session belongs to another device")
        if sess.method == "pin" and now - sess.last_seen_at > timedelta(minutes=settings.staff_idle_minutes):
            sess.revoked_at = now
            db.commit()
            raise fail(401, "idle_locked", "تم قفل الشاشة بسبب عدم الاستخدام، أدخل رقمك السري", "Locked after idle time, enter your PIN")
        user = db.get(User, sess.user_id)
        if user is None or not user.active:
            raise fail(401, "user_inactive", "الحساب غير مفعّل", "Account disabled")
        if now - sess.last_seen_at > timedelta(seconds=20):
            sess.last_seen_at = now
            db.commit()
        ctx.user = user
        ctx.session = sess
    return ctx


def require_user(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if ctx.user is None:
        raise fail(401, "login_required", "سجّل الدخول أولاً", "Please sign in")
    return ctx


def require_master(ctx: Ctx = Depends(require_user)) -> Ctx:
    if not ctx.user.is_master:
        raise fail(403, "master_only", "هذا الإجراء للمالك الرئيسي فقط", "Only the Master Owner can do this")
    return ctx


def require_store_device(ctx: Ctx, store_id: int) -> None:
    """Selling and cash actions need an approved device that belongs to the store."""
    d = ctx.device
    if d is None or d.status != "approved":
        raise fail(403, "device_not_approved", "هذا الجهاز غير معتمد، اطلب من المالك اعتماده",
                   "This device is not approved; ask the owner to approve it")
    if d.kind == "personal":
        if d.owner_user_id != ctx.user_id:
            raise fail(403, "device_not_yours", "هذا الجهاز مسجّل لشخص آخر", "This device is registered to someone else")
        return
    if d.store_id != store_id:
        raise fail(403, "device_wrong_store", "هذا الجهاز تابع لمطعم آخر", "This device belongs to another store")
