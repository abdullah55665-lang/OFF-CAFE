"""Sign-in, devices, sessions, MFA."""
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import Ctx
from ..db import get_db
from ..deps import get_ctx, require_user
from ..errors import fail
from ..models import AuthSession, Device, Store, User
from ..security import hash_secret, new_token, new_totp_secret, token_digest, totp_uri, verify_secret, verify_totp
from ..serialize import device_out, store_out, user_out
from ..services.alerts import raise_alert
from ..services.audit import log_event
from ..services.permissions import rights_summary, user_store_ids

router = APIRouter(prefix="/api", tags=["auth"])


class DeviceRegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str = Field(pattern="^(pos|kds|personal|print_bridge)$")
    store_id: int | None = None


@router.post("/devices/register")
def register_device(body: DeviceRegisterIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    if body.kind != "personal" and not body.store_id:
        raise fail(400, "store_required", "اختر المطعم لهذا الجهاز", "Choose the store for this device")
    if body.store_id and db.get(Store, body.store_id) is None:
        raise fail(404, "store_not_found", "المطعم غير موجود", "Store not found")
    token = new_token()
    dev = Device(name=body.name, kind=body.kind, store_id=body.store_id if body.kind != "personal" else None,
                 token_hash=token_digest(token), status="pending", last_ip=ctx.ip,
                 user_agent=(ctx.user_agent or "")[:255])
    db.add(dev)
    db.flush()
    log_event(db, ctx, "device.registration_requested", store_id=dev.store_id, entity_type="device",
              entity_id=dev.id, after={"name": dev.name, "kind": dev.kind})
    raise_alert(db, store_id=dev.store_id, level="medium", type="device_pending",
                title_ar=f"جهاز جديد ينتظر الاعتماد: {dev.name}",
                title_en=f"New device waiting for approval: {dev.name}",
                data={"device_id": dev.id}, group_key=f"device_pending:{dev.id}")
    db.commit()
    return {"device": device_out(dev), "device_token": token}


@router.get("/public/stores")
def public_stores(db: Session = Depends(get_db)):
    """Names only, so a new device can choose its store before anyone signs in."""
    return [{"id": s.id, "name_ar": s.name_ar, "name_en": s.name_en}
            for s in db.execute(select(Store).where(Store.active.is_(True)).order_by(Store.id)).scalars()]


@router.get("/devices/me")
def device_me(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    if ctx.device is None:
        return {"device": None}
    store = db.get(Store, ctx.device.store_id) if ctx.device.store_id else None
    return {"device": device_out(ctx.device), "store": store_out(store) if store else None}


@router.post("/devices/heartbeat")
def heartbeat(ctx: Ctx = Depends(get_ctx)):
    return {"ok": ctx.device is not None}


def _check_lock(user: User) -> None:
    if user.locked_until and user.locked_until > datetime.now(UTC):
        raise fail(423, "locked", "الحساب مقفل مؤقتاً بسبب محاولات خاطئة", "Account temporarily locked after wrong attempts",
                   until=user.locked_until.isoformat())


def _register_failure(db: Session, ctx: Ctx, user: User, store_id: int | None) -> None:
    settings = get_settings()
    user.failed_attempts += 1
    log_event(db, ctx, "auth.failed", store_id=store_id, entity_type="user", entity_id=user.id,
              after={"attempts": user.failed_attempts})
    if user.failed_attempts >= settings.max_pin_attempts:
        user.locked_until = datetime.now(UTC) + timedelta(minutes=settings.lockout_minutes)
        user.failed_attempts = 0
        raise_alert(db, store_id=store_id, level="high", type="auth_lockout",
                    title_ar=f"محاولات دخول خاطئة متكررة: {user.full_name}",
                    title_en=f"Repeated wrong sign-in attempts: {user.full_name}",
                    data={"user_id": user.id, "device_id": ctx.device_id})
    db.commit()


def _start_session(db: Session, ctx: Ctx, user: User, method: str, store_id: int | None) -> dict:
    settings = get_settings()
    token = new_token()
    now = datetime.now(UTC)
    sess = AuthSession(token_hash=token_digest(token), user_id=user.id, device_id=ctx.device_id, store_id=store_id,
                       method=method, created_at=now, last_seen_at=now,
                       expires_at=now + timedelta(hours=settings.session_hours), ip=ctx.ip,
                       user_agent=(ctx.user_agent or "")[:255])
    db.add(sess)
    user.failed_attempts = 0
    user.locked_until = None
    db.flush()
    ctx.user, ctx.session = user, sess
    log_event(db, ctx, "auth.login", store_id=store_id, entity_type="user", entity_id=user.id,
              after={"method": method, "device_id": ctx.device_id})
    db.commit()
    return {"token": token, **_me(db, ctx)}


def _me(db: Session, ctx: Ctx) -> dict:
    user = ctx.user
    store_ids = user_store_ids(db, user)
    stores = db.execute(select(Store).where(Store.id.in_(store_ids)).order_by(Store.id)).scalars().all()
    return {
        "user": user_out(user, store_ids),
        "rights": rights_summary(db, user),
        "stores": [store_out(s) for s in stores],
        "device": device_out(ctx.device) if ctx.device else None,
        "session": {"id": ctx.session.id, "method": ctx.session.method, "store_id": ctx.session.store_id,
                    "expires_at": ctx.session.expires_at.isoformat()} if ctx.session else None,
        "mfa_setup_required": bool(user.is_master and get_settings().require_owner_mfa and not user.totp_enabled),
        "idle_minutes": get_settings().staff_idle_minutes,
    }


class PasswordLoginIn(BaseModel):
    username: str
    password: str
    totp_code: str | None = None


@router.post("/auth/login")
def password_login(body: PasswordLoginIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    dev = ctx.device
    if dev is None or dev.status == "revoked":
        raise fail(403, "device_required", "سجّل هذا الجهاز أولاً", "Register this device first")
    user = db.execute(select(User).where(User.username == body.username.strip().lower())).scalar_one_or_none()
    if user is None or not user.active or not user.password_hash:
        raise fail(401, "bad_credentials", "اسم المستخدم أو كلمة المرور غير صحيحة", "Wrong username or password")
    _check_lock(user)
    if not verify_secret(user.password_hash, body.password):
        _register_failure(db, ctx, user, dev.store_id)
        raise fail(401, "bad_credentials", "اسم المستخدم أو كلمة المرور غير صحيحة", "Wrong username or password")
    if user.totp_enabled:
        if not body.totp_code:
            raise fail(401, "totp_required", "أدخل رمز التحقق من تطبيق المصادقة", "Enter the code from your authenticator app")
        if not verify_totp(user.totp_secret, body.totp_code):
            _register_failure(db, ctx, user, dev.store_id)
            raise fail(401, "bad_totp", "رمز التحقق غير صحيح", "Wrong verification code")
    if dev.status == "pending":
        if user.is_master:
            dev.status = "approved"
            dev.approved_by = user.id
            dev.approved_at = datetime.now(UTC)
            if dev.kind == "personal":
                dev.owner_user_id = user.id
            log_event(db, Ctx(user=user, device=dev, ip=ctx.ip), "device.approved", store_id=dev.store_id,
                      entity_type="device", entity_id=dev.id, reason="approved by Master Owner sign-in on this device")
            raise_alert(db, store_id=dev.store_id, level="high", type="device_master_signin",
                        title_ar=f"تم اعتماد جهاز جديد بدخول المالك الرئيسي: {dev.name}",
                        title_en=f"New device approved by Master Owner sign-in: {dev.name}",
                        data={"device_id": dev.id})
        else:
            if dev.kind == "personal" and dev.owner_user_id is None:
                dev.owner_user_id = user.id
                db.commit()
            raise fail(403, "device_pending", "هذا الجهاز بانتظار اعتماد المالك", "This device is waiting for the owner's approval")
    if dev.kind == "personal" and dev.owner_user_id not in (None, user.id) and not user.is_master:
        raise fail(403, "device_not_yours", "هذا الجهاز مسجّل لشخص آخر", "This device is registered to someone else")
    if dev.kind == "personal" and dev.owner_user_id is None:
        dev.owner_user_id = user.id
    if dev.kind in ("pos", "kds") and not user.is_master and dev.store_id not in user_store_ids(db, user):
        raise fail(403, "wrong_store", "لست مسجلاً في هذا المطعم", "You are not assigned to this store")
    return _start_session(db, ctx, user, "password", dev.store_id)


class PinLoginIn(BaseModel):
    employee_code: str
    pin: str = Field(min_length=4, max_length=8)


@router.post("/auth/pin-login")
def pin_login(body: PinLoginIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    dev = ctx.device
    if dev is None or dev.status != "approved" or dev.kind not in ("pos", "kds"):
        raise fail(403, "device_not_approved", "الدخول بالرقم السري متاح فقط على أجهزة المطعم المعتمدة",
                   "PIN sign-in only works on approved store devices")
    user = db.execute(select(User).where(User.employee_code == body.employee_code.strip())).scalar_one_or_none()
    if user is None or not user.active or not user.pin_hash:
        raise fail(401, "bad_pin", "رقم الموظف أو الرقم السري غير صحيح", "Wrong employee number or PIN")
    _check_lock(user)
    if user.is_master:
        raise fail(403, "master_no_pin", "المالك الرئيسي لا يدخل على أجهزة البيع", "The Master Owner does not sign in on store devices")
    if dev.store_id not in user_store_ids(db, user):
        raise fail(403, "wrong_store", "لست مسجلاً في هذا المطعم", "You are not assigned to this store")
    if not verify_secret(user.pin_hash, body.pin):
        _register_failure(db, ctx, user, dev.store_id)
        raise fail(401, "bad_pin", "رقم الموظف أو الرقم السري غير صحيح", "Wrong employee number or PIN")
    return _start_session(db, ctx, user, "pin", dev.store_id)


@router.get("/auth/me")
def me(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    return _me(db, ctx)


@router.post("/auth/logout")
def logout(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ctx.session.revoked_at = datetime.now(UTC)
    log_event(db, ctx, "auth.logout", store_id=ctx.session.store_id, entity_type="user", entity_id=ctx.user_id)
    db.commit()
    return {"ok": True}


@router.post("/auth/totp/setup")
def totp_setup(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    user = ctx.user
    if user.totp_enabled:
        raise fail(400, "totp_already", "التحقق بخطوتين مفعّل مسبقاً", "Two-step verification is already on")
    user.totp_secret = new_totp_secret()
    db.commit()
    return {"secret": user.totp_secret, "uri": totp_uri(user.totp_secret, user.username or user.employee_code)}


class TotpEnableIn(BaseModel):
    code: str


@router.post("/auth/totp/enable")
def totp_enable(body: TotpEnableIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    user = ctx.user
    if not verify_totp(user.totp_secret, body.code):
        raise fail(400, "bad_totp", "رمز التحقق غير صحيح", "Wrong verification code")
    user.totp_enabled = True
    log_event(db, ctx, "auth.totp_enabled", entity_type="user", entity_id=user.id)
    db.commit()
    return {"ok": True}


class ChangeSecretIn(BaseModel):
    current: str
    new_pin: str | None = Field(default=None, pattern=r"^\d{4,8}$")
    new_password: str | None = Field(default=None, min_length=8)


@router.post("/auth/change-secret")
def change_secret(body: ChangeSecretIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    user = ctx.user
    if not (verify_secret(user.password_hash, body.current) or verify_secret(user.pin_hash, body.current)):
        raise fail(401, "bad_current", "الرمز الحالي غير صحيح", "Current secret is wrong")
    if body.new_pin:
        user.pin_hash = hash_secret(body.new_pin)
    if body.new_password:
        user.password_hash = hash_secret(body.new_password)
    log_event(db, ctx, "auth.secret_changed", entity_type="user", entity_id=user.id,
              after={"pin": bool(body.new_pin), "password": bool(body.new_password)})
    db.commit()
    return {"ok": True}


def verify_step_up(user: User, secret: str | None) -> bool:
    """Approvals re-check the approver's own PIN or password (and TOTP code when given)."""
    if not secret:
        return False
    return verify_secret(user.pin_hash, secret) or verify_secret(user.password_hash, secret)
