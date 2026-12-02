"""Shifts, cash movements, withdrawals, manual consumption, files, daily closing."""
import hashlib
import os
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import Ctx
from ..db import get_db
from ..deps import require_store_device, require_user
from ..errors import fail
from ..models import Beneficiary, CashMovement, Closing, ConsumptionEntry, FileObj, Shift, Store, Supplier, User
from ..serialize import D, out
from ..services import cash as cash_svc
from ..services import closing as cl
from ..services.audit import log_event
from ..services.business_day import current_day, get_or_open_day
from ..services.events import emit
from ..services.permissions import has_right, require, user_store_ids

router = APIRouter(prefix="/api", tags=["money"])

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "application/pdf"}


def _store(db: Session, store_id: int) -> Store:
    s = db.get(Store, store_id)
    if s is None:
        raise fail(404, "store_not_found", "المطعم غير موجود", "Store not found")
    return s


# --- Files (receipt photos, Z reports) ------------------------------------------------

@router.post("/files")
async def upload(store_id: int | None = None, file: UploadFile = File(...), ctx: Ctx = Depends(require_user),
                 db: Session = Depends(get_db)):
    if file.content_type not in ALLOWED_TYPES:
        raise fail(400, "bad_file", "يسمح بالصور أو PDF فقط", "Only images or PDF are allowed")
    data = await file.read()
    if len(data) > 12 * 1024 * 1024:
        raise fail(400, "too_big", "الملف أكبر من 12 ميجا", "File larger than 12 MB")
    digest = hashlib.sha256(data).hexdigest()
    folder = Path(get_settings().upload_dir) / digest[:2]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / digest
    if not path.exists():
        path.write_bytes(data)
    f = FileObj(store_id=store_id, filename=os.path.basename(file.filename or "upload")[:255],
                content_type=file.content_type, size=len(data), sha256=digest, path=str(path),
                uploaded_by=ctx.user_id)
    db.add(f)
    db.flush()
    log_event(db, ctx, "file.uploaded", store_id=store_id, entity_type="file", entity_id=f.id,
              after={"sha256": digest, "size": len(data)})
    db.commit()
    return {"id": f.id, "sha256": digest, "size": len(data), "content_type": f.content_type}


@router.get("/files/{file_id}")
def get_file(file_id: str, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    f = db.get(FileObj, file_id)
    if f is None:
        raise fail(404, "not_found", "الملف غير موجود", "File not found")
    if f.store_id and f.store_id not in user_store_ids(db, ctx.user):
        raise fail(403, "forbidden", "غير مسموح", "Not allowed")
    return FileResponse(f.path, media_type=f.content_type, filename=f.filename)


# --- Shifts ----------------------------------------------------------------------------

class ShiftIn(BaseModel):
    store_id: int


@router.post("/shifts/open")
def open_shift(body: ShiftIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    sh = cash_svc.open_shift(db, ctx, _store(db, body.store_id))
    db.commit()
    return out({"id": sh.id, "store_id": sh.store_id, "opened_at": sh.opened_at, "status": sh.status})


class ShiftCloseIn(BaseModel):
    handover_to: int | None = None
    handover_count: str | None = None


@router.post("/shifts/{shift_id}/close")
def close_shift(shift_id: int, body: ShiftCloseIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    sh = cash_svc.close_shift(db, ctx, shift_id, body.handover_to, body.handover_count)
    db.commit()
    return out({"id": sh.id, "status": sh.status, "closed_at": sh.closed_at})


@router.get("/shifts")
def list_shifts(store_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    require(db, ctx.user, "orders.view", store_id)
    users = dict(db.execute(select(User.id, User.full_name)).all())
    rows = db.execute(select(Shift).where(Shift.store_id == store_id).order_by(Shift.id.desc()).limit(50)).scalars()
    return [out({"id": s.id, "user_id": s.user_id, "user_name": users.get(s.user_id), "opened_at": s.opened_at,
                 "closed_at": s.closed_at, "status": s.status, "device_id": s.device_id}) for s in rows]


# --- Cash movements ----------------------------------------------------------------------

class MovementIn(BaseModel):
    store_id: int
    type: str
    amount: str
    payment_method: str = "cash"
    description: str | None = None
    category: str | None = None
    supplier_id: int | None = None
    supplier_name: str | None = None
    supplier_trn: str | None = None
    invoice_no: str | None = None
    invoice_date: date | None = None
    invoice_total: str | None = None
    vat_amount: str | None = None
    person_user_id: int | None = None
    person_name: str | None = None
    photo_file_id: str | None = None


@router.post("/cash/movements")
def create_movement(body: MovementIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    m = cash_svc.record_movement(db, ctx, _store(db, body.store_id), body.model_dump())
    db.commit()
    users = dict(db.execute(select(User.id, User.full_name)).all())
    suppliers = dict(db.execute(select(Supplier.id, Supplier.name)).all())
    return cash_svc.movement_out(m, users, suppliers)


@router.get("/cash/movements")
def list_movements(store_id: int, business_date: date | None = None, ctx: Ctx = Depends(require_user),
                   db: Session = Depends(get_db)):
    require(db, ctx.user, "orders.view", store_id)
    store = _store(db, store_id)
    q = select(CashMovement).where(CashMovement.store_id == store_id)
    if business_date:
        q = q.where(CashMovement.business_date == business_date)
    else:
        day = current_day(db, store)
        q = q.where(CashMovement.business_day_id == (day.id if day else -1))
    users = dict(db.execute(select(User.id, User.full_name)).all())
    suppliers = dict(db.execute(select(Supplier.id, Supplier.name)).all())
    return [cash_svc.movement_out(m, users, suppliers) for m in db.execute(q.order_by(CashMovement.id.desc())).scalars()]


class ConfirmIn(BaseModel):
    secret: str


@router.post("/cash/movements/{movement_id}/confirm")
def confirm_withdrawal(movement_id: int, body: ConfirmIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    m = cash_svc.confirm_withdrawal(db, ctx, movement_id, body.secret)
    db.commit()
    return cash_svc.movement_out(m)


@router.get("/cash/my-withdrawals")
def my_withdrawals(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.execute(select(CashMovement).where(CashMovement.type == "withdrawal",
                                                 CashMovement.person_user_id == ctx.user_id)
                      .order_by(CashMovement.id.desc()).limit(100)).scalars()
    return [cash_svc.movement_out(m) for m in rows]


# --- Manual consumption (stores still selling on Loyverse) ----------------------------------

class ManualConsumptionIn(BaseModel):
    store_id: int
    beneficiary_id: int
    amount: str
    items_text: str
    type: str = "employee_meal"
    note: str | None = None


@router.post("/consumption")
def manual_consumption(body: ManualConsumptionIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    from ..services.approvals import request_approval

    store = _store(db, body.store_id)
    require(db, ctx.user, "consumption.record", store.id)
    require_store_device(ctx, store.id)
    ben = db.get(Beneficiary, body.beneficiary_id)
    if ben is None or not ben.active or ben.store_id not in (None, store.id):
        raise fail(403, "beneficiary_blocked", "هذا الشخص غير موجود في قائمة الاستهلاك المعتمدة",
                   "This person is not on the approved consumption list")
    amount = D(body.amount)
    if amount <= 0:
        raise fail(400, "bad_amount", "المبلغ غير صحيح", "Invalid amount")
    day = get_or_open_day(db, store)
    used = db.execute(select(func.coalesce(func.sum(ConsumptionEntry.amount), 0)).where(
        ConsumptionEntry.beneficiary_id == ben.id, ConsumptionEntry.business_date == day.business_date,
        ConsumptionEntry.status != "denied")).scalar()
    status = "approved" if D(used) + amount <= ben.daily_allowance else "pending"
    e = ConsumptionEntry(store_id=store.id, business_day_id=day.id, business_date=day.business_date,
                         beneficiary_id=ben.id, type=body.type, amount=amount, items_text=body.items_text,
                         status=status, note=body.note, created_by=ctx.user_id, device_id=ctx.device_id)
    db.add(e)
    db.flush()
    log_event(db, ctx, "consumption.recorded", store_id=store.id, entity_type="consumption", entity_id=e.id,
              after={"beneficiary": ben.name, "items": body.items_text, "status": status}, amount=amount,
              business_date=day.business_date)
    if status == "pending":
        request_approval(db, ctx, "consumption", store.id, amount=amount, consumption_id=e.id,
                         reason_text=f"{ben.name}: {body.items_text}", level="high")
    emit(db, "consumption.recorded", store.id, {"id": e.id})
    db.commit()
    return out({"id": e.id, "status": status, "amount": amount})


# --- Daily closing ---------------------------------------------------------------------

def _closing(db: Session, ctx: Ctx, closing_id: int) -> tuple[Closing, Store]:
    c = db.get(Closing, closing_id)
    if c is None:
        raise fail(404, "not_found", "التقفيل غير موجود", "Closing not found")
    if not (has_right(db, ctx.user, "closing.perform", c.store_id) or has_right(db, ctx.user, "reports.view", c.store_id)):
        raise fail(403, "forbidden", "غير مسموح", "Not allowed")
    return c, db.get(Store, c.store_id)


@router.get("/closings/current")
def current_closing(store_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    store = _store(db, store_id)
    c = cl.get_or_create_closing(db, ctx, store)
    db.commit()
    return cl.closing_view(db, store, c)


@router.get("/closings")
def list_closings(store_id: int | None = None, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ids = [s for s in user_store_ids(db, ctx.user) if store_id in (None, s)]
    ids = [s for s in ids if has_right(db, ctx.user, "reports.view", s) or has_right(db, ctx.user, "closing.review", s)]
    rows = db.execute(select(Closing).where(Closing.store_id.in_(ids)).order_by(Closing.business_date.desc(),
                                                                                 Closing.version.desc()).limit(120)).scalars()
    users = dict(db.execute(select(User.id, User.full_name)).all())
    return [out({"id": c.id, "store_id": c.store_id, "business_date": c.business_date, "version": c.version,
                 "status": c.status, "net_sales": c.net_sales, "expected_cash": c.expected_cash,
                 "counted_cash": c.counted_cash, "variance": c.variance, "submitted_by": users.get(c.submitted_by),
                 "submitted_at": c.submitted_at, "acknowledged_at": c.acknowledged_at}) for c in rows]


@router.get("/closings/{closing_id}")
def get_closing(closing_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    reveal = None
    if has_right(db, ctx.user, "reports.view", c.store_id) and c.status != "draft":
        reveal = True
    return cl.closing_view(db, store, c, reveal=reveal)


class CountIn(BaseModel):
    breakdown: dict[str, int]


@router.post("/closings/{closing_id}/count")
def count(closing_id: int, body: CountIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    cl.submit_count(db, ctx, c, body.breakdown)
    db.commit()
    return cl.closing_view(db, store, c)


class ZIn(BaseModel):
    terminal_id: int
    total: str
    txn_count: int = 0
    batch_no: str | None = None
    photo_file_id: str | None = None


@router.post("/closings/{closing_id}/z-reports")
def z_report(closing_id: int, body: ZIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    cl.add_z_report(db, ctx, c, body.model_dump())
    db.commit()
    return cl.closing_view(db, store, c)


class PlatformIn(BaseModel):
    platform: str
    total: str
    order_count: int = 0
    photo_file_id: str | None = None


@router.post("/closings/{closing_id}/platforms")
def platform_total(closing_id: int, body: PlatformIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    cl.add_platform_total(db, ctx, c, body.model_dump())
    db.commit()
    return cl.closing_view(db, store, c)


class SubmitIn(BaseModel):
    declared_net_sales: str | None = None
    explanation: str | None = None
    force: bool = False
    packaging: dict | None = None


@router.post("/closings/{closing_id}/submit")
def submit(closing_id: int, body: SubmitIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    cl.submit(db, ctx, c, body.declared_net_sales, body.explanation, body.force, body.packaging)
    db.commit()
    return cl.closing_view(db, store, c)


class NoteIn(BaseModel):
    note: str | None = None


@router.post("/closings/{closing_id}/acknowledge")
def acknowledge(closing_id: int, body: NoteIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    cl.acknowledge(db, ctx, c, body.note)
    db.commit()
    return cl.closing_view(db, store, c)


@router.post("/closings/{closing_id}/review")
def review(closing_id: int, body: NoteIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    require(db, ctx.user, "closing.review", c.store_id)
    c.review_note = body.note
    c.reviewed_by = ctx.user_id
    log_event(db, ctx, "closing.reviewed", store_id=c.store_id, entity_type="closing", entity_id=c.id, reason=body.note)
    db.commit()
    return cl.closing_view(db, store, c)


@router.post("/closings/{closing_id}/revise")
def revise(closing_id: int, body: NoteIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    c, store = _closing(db, ctx, closing_id)
    new = cl.revise(db, ctx, c, body.note or "")
    db.commit()
    return cl.closing_view(db, store, new)


@router.get("/closings/{closing_id}/pdf")
def closing_pdf(closing_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    from ..services.pdf import closing_pdf as make_pdf

    c, store = _closing(db, ctx, closing_id)
    if c.status == "draft":
        raise fail(409, "not_submitted", "أرسل التقفيل أولاً", "Submit the closing first")
    pdf = make_pdf(db, store, c)
    name = f"closing-{store.code}-{c.business_date}-v{c.version}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})
