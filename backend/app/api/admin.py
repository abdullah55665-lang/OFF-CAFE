"""Stores, people, rights (Master Owner), devices, terminals, beneficiaries, suppliers, menu, settings."""
from datetime import UTC, datetime, time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import Ctx
from ..db import get_db
from ..deps import require_master, require_user
from ..enums import ALL_RIGHTS, APPROVAL_RIGHTS, GRANTABLE_RIGHTS, OPERATIONAL_RIGHTS, ROLE_TEMPLATES, ROLES
from ..errors import fail
from ..models import Beneficiary, Category, Device, Grant, Item, Setting, Store, Supplier, Terminal, User, UserStore
from ..security import hash_secret
from ..serialize import D, device_out, out, store_out, user_out
from ..services.alerts import raise_alert
from ..services.audit import log_event
from ..services.events import emit
from ..services.permissions import has_right, require, user_store_ids

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/meta")
def meta(ctx: Ctx = Depends(require_user)):
    return {
        "roles": ROLES, "operational_rights": OPERATIONAL_RIGHTS, "approval_rights": APPROVAL_RIGHTS,
        "grantable_rights": GRANTABLE_RIGHTS, "role_templates": {k: sorted(v) for k, v in ROLE_TEMPLATES.items()},
    }


# --- Stores --------------------------------------------------------------------

class StoreIn(BaseModel):
    code: str | None = None
    name_ar: str | None = None
    name_en: str | None = None
    trn: str | None = None
    address: str | None = None
    receipt_prefix: str | None = None
    sales_source: str | None = Field(default=None, pattern="^(salma|loyverse)$")
    loyverse_store_id: str | None = None
    closing_late_time: str | None = None
    hard_cutover_time: str | None = None
    shortage_tolerance: str | None = None
    unpaid_kitchen_minutes: int | None = None
    require_car_plate: bool | None = None
    cashier_discount_limit: str | None = None
    cashout_limit: str | None = None
    waste_alert_limit: str | None = None
    packaging_enabled: bool | None = None
    active: bool | None = None


@router.get("/stores")
def list_stores(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ids = user_store_ids(db, ctx.user)
    return [store_out(s) for s in db.execute(select(Store).where(Store.id.in_(ids)).order_by(Store.id)).scalars()]


def _apply_store(s: Store, body: StoreIn) -> dict:
    changes = {}
    for field, value in body.model_dump(exclude_none=True).items():
        if field in ("closing_late_time", "hard_cutover_time"):
            value = time.fromisoformat(value)
        elif field in ("shortage_tolerance", "cashier_discount_limit", "cashout_limit", "waste_alert_limit"):
            value = D(value)
        changes[field] = str(value)
        setattr(s, field, value)
    return changes


@router.post("/stores")
def create_store(body: StoreIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    if not (body.code and body.name_ar and body.name_en):
        raise fail(400, "fields_required", "الرمز والاسم بالعربي والإنجليزي مطلوبة", "Code and both names are required")
    s = Store(code=body.code.upper(), name_ar=body.name_ar, name_en=body.name_en)
    changes = _apply_store(s, body)
    db.add(s)
    db.flush()
    log_event(db, ctx, "store.created", store_id=s.id, entity_type="store", entity_id=s.id, after=changes)
    db.commit()
    return store_out(s)


@router.patch("/stores/{store_id}")
def update_store(store_id: int, body: StoreIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    s = db.get(Store, store_id)
    if s is None:
        raise fail(404, "not_found", "المطعم غير موجود", "Store not found")
    before = store_out(s)
    changes = _apply_store(s, body)
    log_event(db, ctx, "store.updated", store_id=s.id, entity_type="store", entity_id=s.id, before=before, after=changes)
    db.commit()
    return store_out(s)


# --- Users ----------------------------------------------------------------------

class UserIn(BaseModel):
    full_name: str | None = None
    username: str | None = None
    employee_code: str | None = None
    phone: str | None = None
    role: str | None = None
    is_partner: bool | None = None
    language: str | None = Field(default=None, pattern="^(ar|en)$")
    active: bool | None = None
    pin: str | None = Field(default=None, pattern=r"^\d{4,8}$")
    password: str | None = Field(default=None, min_length=8)
    store_ids: list[int] | None = None


def _can_manage_users(db: Session, ctx: Ctx, store_ids: list[int] | None) -> None:
    if ctx.user.is_master:
        return
    for sid in store_ids or [None]:
        require(db, ctx.user, "employees.manage", sid)


@router.get("/users")
def list_users(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    mine = user_store_ids(db, ctx.user)
    users = db.execute(select(User).order_by(User.id)).scalars().all()
    result = []
    for u in users:
        ids = user_store_ids(db, u)
        if ctx.user.is_master or (ids & mine and any(has_right(db, ctx.user, "employees.manage", s) for s in ids & mine)) \
                or u.id == ctx.user_id:
            result.append(user_out(u, ids))
    return result


@router.get("/people")
def list_people(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    """Minimal list (id, name, role, partner) for pickers such as wages, withdrawals, handover."""
    return [{"id": u.id, "full_name": u.full_name, "role": u.role, "is_partner": u.is_partner or u.is_master,
             "employee_code": u.employee_code}
            for u in db.execute(select(User).where(User.active.is_(True)).order_by(User.full_name)).scalars()]


@router.post("/users")
def create_user(body: UserIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    _can_manage_users(db, ctx, body.store_ids)
    if not (body.full_name and body.employee_code and body.role):
        raise fail(400, "fields_required", "الاسم ورقم الموظف والدور مطلوبة", "Name, employee number and role are required")
    if body.role not in ROLES or body.role == "master":
        raise fail(400, "bad_role", "الدور غير صحيح", "Invalid role")
    if body.is_partner and not ctx.user.is_master:
        raise fail(403, "master_only", "فقط المالك الرئيسي يحدد الشركاء", "Only the Master Owner marks partners")
    if db.execute(select(User).where(User.employee_code == body.employee_code)).first():
        raise fail(409, "code_taken", "رقم الموظف مستخدم", "Employee number already used")
    if body.username and db.execute(select(User).where(User.username == body.username.lower())).first():
        raise fail(409, "username_taken", "اسم المستخدم مستخدم", "Username already used")
    u = User(full_name=body.full_name, username=body.username.lower() if body.username else None,
             employee_code=body.employee_code, phone=body.phone, role=body.role, is_partner=bool(body.is_partner),
             language=body.language or "ar", pin_hash=hash_secret(body.pin) if body.pin else None,
             password_hash=hash_secret(body.password) if body.password else None)
    db.add(u)
    db.flush()
    for sid in body.store_ids or []:
        db.add(UserStore(user_id=u.id, store_id=sid))
    log_event(db, ctx, "user.created", entity_type="user", entity_id=u.id,
              after={"name": u.full_name, "role": u.role, "stores": body.store_ids, "partner": u.is_partner})
    db.commit()
    return user_out(u, set(body.store_ids or []))


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise fail(404, "not_found", "المستخدم غير موجود", "User not found")
    if u.is_master and not ctx.user.is_master:
        raise fail(403, "master_protected", "لا يمكن تعديل حساب المالك الرئيسي", "The Master Owner account cannot be changed")
    if u.is_master and body.active is False:
        raise fail(403, "master_protected", "لا يمكن إيقاف حساب المالك الرئيسي", "The Master Owner account cannot be disabled")
    _can_manage_users(db, ctx, list(user_store_ids(db, u)) or None)
    approver = any(g.right in APPROVAL_RIGHTS for g in db.execute(select(Grant).where(
        Grant.user_id == u.id, Grant.revoked_at.is_(None))).scalars())
    if approver and not ctx.user.is_master:
        raise fail(403, "master_only", "فقط المالك الرئيسي يعدّل حسابات أصحاب صلاحيات الموافقة",
                   "Only the Master Owner can change users who hold approval rights")
    if body.is_partner is not None and not ctx.user.is_master:
        raise fail(403, "master_only", "فقط المالك الرئيسي يحدد الشركاء", "Only the Master Owner marks partners")
    changes = {}
    for f in ("full_name", "phone", "role", "is_partner", "language", "active", "employee_code"):
        v = getattr(body, f)
        if v is not None:
            if f == "role" and (v not in ROLES or v == "master"):
                raise fail(400, "bad_role", "الدور غير صحيح", "Invalid role")
            changes[f] = v
            setattr(u, f, v)
    if body.username is not None:
        u.username = body.username.lower() or None
        changes["username"] = u.username
    if body.pin:
        u.pin_hash = hash_secret(body.pin)
        changes["pin"] = "changed"
    if body.password:
        u.password_hash = hash_secret(body.password)
        changes["password"] = "changed"
    if body.store_ids is not None:
        u.stores.clear()
        db.flush()
        for sid in body.store_ids:
            db.add(UserStore(user_id=u.id, store_id=sid))
        changes["stores"] = body.store_ids
    log_event(db, ctx, "user.updated", entity_type="user", entity_id=u.id, after=changes)
    db.commit()
    return user_out(u, user_store_ids(db, u))


# --- Rights (Master Owner only, D-9) ------------------------------------------------

class GrantIn(BaseModel):
    user_id: int
    right: str
    store_id: int | None = None
    max_amount: str | None = None
    expires_at: datetime | None = None
    secret: str


def _grant_out(g: Grant) -> dict:
    return out({"id": g.id, "user_id": g.user_id, "right": g.right, "right_label": GRANTABLE_RIGHTS.get(g.right),
                "store_id": g.store_id, "max_amount": g.max_amount, "expires_at": g.expires_at,
                "granted_by": g.granted_by, "granted_at": g.granted_at, "revoked_at": g.revoked_at})


@router.get("/grants")
def list_grants(include_revoked: bool = False, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    q = select(Grant).order_by(Grant.id.desc())
    if not include_revoked:
        q = q.where(Grant.revoked_at.is_(None))
    return [_grant_out(g) for g in db.execute(q).scalars()]


@router.post("/grants")
def create_grant(body: GrantIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    from .auth import verify_step_up

    if not verify_step_up(ctx.user, body.secret):
        raise fail(401, "step_up_failed", "أدخل رقمك السري أو كلمة المرور لتأكيد منح الصلاحية",
                   "Enter your PIN or password to confirm the grant")
    if body.right not in GRANTABLE_RIGHTS:
        raise fail(400, "bad_right", "صلاحية غير معروفة", "Unknown right")
    user = db.get(User, body.user_id)
    if user is None or user.is_master:
        raise fail(400, "bad_user", "اختر موظفاً", "Choose an employee")
    g = Grant(user_id=user.id, right=body.right, store_id=body.store_id,
              max_amount=D(body.max_amount) if body.max_amount not in (None, "") else None,
              expires_at=body.expires_at, granted_by=ctx.user_id)
    db.add(g)
    db.flush()
    log_event(db, ctx, "rights.granted", store_id=body.store_id, entity_type="grant", entity_id=g.id,
              after=_grant_out(g) | {"user": user.full_name})
    raise_alert(db, store_id=None, level="medium", type="rights_changed",
                title_ar=f"منح صلاحية «{GRANTABLE_RIGHTS[g.right][0]}» إلى {user.full_name}",
                title_en=f"Granted «{GRANTABLE_RIGHTS[g.right][1]}» to {user.full_name}", data={"grant_id": g.id})
    emit(db, "rights.changed", None, {"user_id": user.id})
    db.commit()
    return _grant_out(g)


class RevokeIn(BaseModel):
    secret: str


@router.post("/grants/{grant_id}/revoke")
def revoke_grant(grant_id: int, body: RevokeIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    from .auth import verify_step_up

    if not verify_step_up(ctx.user, body.secret):
        raise fail(401, "step_up_failed", "أدخل رقمك السري أو كلمة المرور", "Enter your PIN or password")
    g = db.get(Grant, grant_id)
    if g is None or g.revoked_at is not None:
        raise fail(404, "not_found", "الصلاحية غير موجودة", "Grant not found")
    g.revoked_at = datetime.now(UTC)
    g.revoked_by = ctx.user_id
    log_event(db, ctx, "rights.revoked", store_id=g.store_id, entity_type="grant", entity_id=g.id,
              before=_grant_out(g))
    emit(db, "rights.changed", None, {"user_id": g.user_id})
    db.commit()
    return _grant_out(g)


# --- Devices -------------------------------------------------------------------------

@router.get("/devices")
def list_devices(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    devs = db.execute(select(Device).order_by(Device.id.desc())).scalars().all()
    return [device_out(d) for d in devs if ctx.user.is_master or has_right(db, ctx.user, "devices.register", d.store_id)]


class DeviceDecisionIn(BaseModel):
    approve: bool
    owner_user_id: int | None = None
    name: str | None = None


@router.post("/devices/{device_id}/decision")
def decide_device(device_id: int, body: DeviceDecisionIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    d = db.get(Device, device_id)
    if d is None:
        raise fail(404, "not_found", "الجهاز غير موجود", "Device not found")
    if d.kind == "personal" and not ctx.user.is_master:
        raise fail(403, "master_only", "الأجهزة الشخصية يعتمدها المالك الرئيسي فقط", "Only the Master Owner approves personal devices")
    require(db, ctx.user, "devices.register", d.store_id)
    if body.name:
        d.name = body.name
    if body.approve:
        d.status = "approved"
        d.approved_by = ctx.user_id
        d.approved_at = datetime.now(UTC)
        if d.kind == "personal" and body.owner_user_id:
            d.owner_user_id = body.owner_user_id
    else:
        d.status = "revoked"
    log_event(db, ctx, "device.approved" if body.approve else "device.revoked", store_id=d.store_id,
              entity_type="device", entity_id=d.id, after={"owner_user_id": d.owner_user_id, "name": d.name})
    db.commit()
    return device_out(d)


# --- Terminals ----------------------------------------------------------------------

class TerminalIn(BaseModel):
    store_id: int
    name: str
    tid: str | None = None
    provider: str | None = None
    active: bool = True


@router.get("/terminals")
def list_terminals(store_id: int | None = None, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ids = user_store_ids(db, ctx.user)
    q = select(Terminal).where(Terminal.store_id.in_(ids)).order_by(Terminal.id)
    if store_id:
        q = q.where(Terminal.store_id == store_id)
    return [{"id": t.id, "store_id": t.store_id, "name": t.name, "tid": t.tid, "provider": t.provider,
             "active": t.active} for t in db.execute(q).scalars()]


@router.post("/terminals")
def create_terminal(body: TerminalIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    t = Terminal(store_id=body.store_id, name=body.name, tid=body.tid, provider=body.provider or "Network International",
                 active=body.active)
    db.add(t)
    db.flush()
    log_event(db, ctx, "terminal.created", store_id=t.store_id, entity_type="terminal", entity_id=t.id,
              after={"name": t.name, "tid": t.tid})
    db.commit()
    return {"id": t.id, "store_id": t.store_id, "name": t.name, "tid": t.tid, "provider": t.provider, "active": t.active}


@router.patch("/terminals/{terminal_id}")
def update_terminal(terminal_id: int, body: TerminalIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    t = db.get(Terminal, terminal_id)
    if t is None:
        raise fail(404, "not_found", "الماكينة غير موجودة", "Terminal not found")
    t.name, t.tid, t.active = body.name, body.tid, body.active
    log_event(db, ctx, "terminal.updated", store_id=t.store_id, entity_type="terminal", entity_id=t.id,
              after={"name": t.name, "tid": t.tid, "active": t.active})
    db.commit()
    return {"id": t.id, "store_id": t.store_id, "name": t.name, "tid": t.tid, "provider": t.provider, "active": t.active}


# --- Beneficiaries ---------------------------------------------------------------------

class BeneficiaryIn(BaseModel):
    name: str
    user_id: int | None = None
    store_id: int | None = None
    kind: str = Field(default="employee", pattern="^(employee|management|owner)$")
    daily_allowance: str = "0"
    active: bool = True


def _ben_out(b: Beneficiary) -> dict:
    return out({"id": b.id, "name": b.name, "user_id": b.user_id, "store_id": b.store_id, "kind": b.kind,
                "daily_allowance": b.daily_allowance, "active": b.active})


@router.get("/beneficiaries")
def list_beneficiaries(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    return [_ben_out(b) for b in db.execute(select(Beneficiary).order_by(Beneficiary.name)).scalars()]


@router.post("/beneficiaries")
def create_beneficiary(body: BeneficiaryIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    require(db, ctx.user, "beneficiaries.manage", body.store_id)
    b = Beneficiary(name=body.name, user_id=body.user_id, store_id=body.store_id, kind=body.kind,
                    daily_allowance=D(body.daily_allowance), active=body.active)
    db.add(b)
    db.flush()
    log_event(db, ctx, "beneficiary.created", store_id=b.store_id, entity_type="beneficiary", entity_id=b.id,
              after=_ben_out(b))
    db.commit()
    return _ben_out(b)


@router.patch("/beneficiaries/{ben_id}")
def update_beneficiary(ben_id: int, body: BeneficiaryIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    b = db.get(Beneficiary, ben_id)
    if b is None:
        raise fail(404, "not_found", "غير موجود", "Not found")
    require(db, ctx.user, "beneficiaries.manage", b.store_id)
    before = _ben_out(b)
    b.name, b.user_id, b.store_id, b.kind = body.name, body.user_id, body.store_id, body.kind
    b.daily_allowance, b.active = D(body.daily_allowance), body.active
    log_event(db, ctx, "beneficiary.updated", store_id=b.store_id, entity_type="beneficiary", entity_id=b.id,
              before=before, after=_ben_out(b))
    db.commit()
    return _ben_out(b)


# --- Suppliers -------------------------------------------------------------------------

class SupplierIn(BaseModel):
    name: str
    trn: str | None = None
    phone: str | None = None


@router.get("/suppliers")
def list_suppliers(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    return [{"id": s.id, "name": s.name, "trn": s.trn, "phone": s.phone, "active": s.active}
            for s in db.execute(select(Supplier).order_by(Supplier.name)).scalars()]


@router.post("/suppliers")
def create_supplier(body: SupplierIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    if not any(has_right(db, ctx.user, "cash.record", s) for s in user_store_ids(db, ctx.user)):
        raise fail(403, "forbidden", "ليس لديك صلاحية", "Not allowed")
    if db.execute(select(Supplier).where(Supplier.name == body.name.strip())).first():
        raise fail(409, "exists", "المورد موجود", "Supplier exists")
    s = Supplier(name=body.name.strip(), trn=body.trn, phone=body.phone)
    db.add(s)
    db.flush()
    log_event(db, ctx, "supplier.created", entity_type="supplier", entity_id=s.id, after={"name": s.name, "trn": s.trn})
    db.commit()
    return {"id": s.id, "name": s.name, "trn": s.trn, "phone": s.phone, "active": s.active}


# --- Menu ------------------------------------------------------------------------------

class CategoryIn(BaseModel):
    store_id: int
    name_ar: str
    name_en: str
    sort: int = 0
    color: str | None = None
    active: bool = True


class ItemIn(BaseModel):
    store_id: int
    category_id: int | None = None
    name_ar: str
    name_en: str
    price: str
    channel_prices: dict[str, str] = {}
    station: str = "kitchen"
    sort: int = 0
    active: bool = True


def _item_out(i: Item) -> dict:
    return out({"id": i.id, "store_id": i.store_id, "category_id": i.category_id, "name_ar": i.name_ar,
                "name_en": i.name_en, "price": i.price, "channel_prices": i.channel_prices, "station": i.station,
                "sort": i.sort, "active": i.active})


@router.get("/menu")
def get_menu(store_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    require(db, ctx.user, "orders.view", store_id)
    cats = db.execute(select(Category).where(Category.store_id == store_id).order_by(Category.sort, Category.id)).scalars()
    items = db.execute(select(Item).where(Item.store_id == store_id).order_by(Item.sort, Item.name_en)).scalars()
    return {"categories": [{"id": c.id, "name_ar": c.name_ar, "name_en": c.name_en, "sort": c.sort, "color": c.color,
                            "active": c.active} for c in cats],
            "items": [_item_out(i) for i in items]}


@router.post("/menu/categories")
def create_category(body: CategoryIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    require(db, ctx.user, "catalogue.manage", body.store_id)
    c = Category(**body.model_dump())
    db.add(c)
    db.flush()
    log_event(db, ctx, "menu.category_created", store_id=c.store_id, entity_type="category", entity_id=c.id,
              after=body.model_dump())
    db.commit()
    return {"id": c.id, **body.model_dump()}


@router.post("/menu/items")
def create_item(body: ItemIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    require(db, ctx.user, "catalogue.manage", body.store_id)
    i = Item(store_id=body.store_id, category_id=body.category_id, name_ar=body.name_ar, name_en=body.name_en,
             price=D(body.price), channel_prices={k: str(D(v)) for k, v in body.channel_prices.items() if v not in ("", None)},
             station=body.station, sort=body.sort, active=body.active)
    db.add(i)
    db.flush()
    log_event(db, ctx, "menu.item_created", store_id=i.store_id, entity_type="item", entity_id=i.id, after=_item_out(i))
    db.commit()
    return _item_out(i)


@router.patch("/menu/items/{item_id}")
def update_item(item_id: int, body: ItemIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    i = db.get(Item, item_id)
    if i is None:
        raise fail(404, "not_found", "الصنف غير موجود", "Item not found")
    require(db, ctx.user, "catalogue.manage", i.store_id)
    if D(body.price) != i.price:
        require(db, ctx.user, "approve.price_change", i.store_id)
    before = _item_out(i)
    i.category_id, i.name_ar, i.name_en, i.price = body.category_id, body.name_ar, body.name_en, D(body.price)
    i.channel_prices = {k: str(D(v)) for k, v in body.channel_prices.items() if v not in ("", None)}
    i.station, i.sort, i.active = body.station, body.sort, body.active
    log_event(db, ctx, "menu.item_updated", store_id=i.store_id, entity_type="item", entity_id=i.id,
              before=before, after=_item_out(i))
    if before["price"] != _item_out(i)["price"]:
        raise_alert(db, store_id=i.store_id, level="medium", type="price_changed",
                    title_ar=f"تغيير سعر {i.name_ar}: {before['price']} ← {i.price}",
                    title_en=f"Price change {i.name_en}: {before['price']} → {i.price}", data={"item_id": i.id})
    db.commit()
    return _item_out(i)


# --- Settings ----------------------------------------------------------------------------

class TelegramIn(BaseModel):
    ids: list[str]


@router.get("/settings")
def get_settings_view(ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    from ..config import get_settings
    from ..services.loyverse import configured

    tg = db.get(Setting, "telegram_chat_ids")
    lv = db.get(Setting, "loyverse_state")
    return {
        "telegram_bot_configured": bool(get_settings().telegram_bot_token),
        "telegram_chat_ids": (tg.value or {}).get("ids", []) if tg else [],
        "loyverse_configured": configured(), "loyverse_state": lv.value if lv else None,
        "ai_configured": bool(get_settings().ai_api_key),
    }


@router.put("/settings/telegram")
def set_telegram(body: TelegramIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    row = db.get(Setting, "telegram_chat_ids")
    value = {"ids": [i.strip() for i in body.ids if i.strip()]}
    if row is None:
        db.add(Setting(key="telegram_chat_ids", value=value))
    else:
        row.value = value
    log_event(db, ctx, "settings.telegram", after=value)
    db.commit()
    return value


@router.post("/settings/telegram/test")
def test_telegram(ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    from ..services.notifier import send_telegram, telegram_configured

    if not telegram_configured(db):
        raise fail(400, "telegram_not_configured", "تيليجرام غير مضبوط (رمز البوت أو رقم المحادثة)",
                   "Telegram is not configured (bot token or chat id)")
    send_telegram(db, "✅ اختبار تنبيهات سلمى — SALMA test alert")
    return {"ok": True}
