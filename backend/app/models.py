"""Database models. Money is NUMERIC(12,2) mapped to Decimal; timestamps are UTC."""
import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

Money = Numeric(12, 2)


def uid() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Stores, people, rights ---------------------------------------------------

class Store(Base, TimestampMixin):
    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    trn: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(255))
    receipt_prefix: Mapped[str] = mapped_column(String(10), default="")
    sales_source: Mapped[str] = mapped_column(String(20), default="salma")  # salma | loyverse
    loyverse_store_id: Mapped[str | None] = mapped_column(String(64))
    closing_late_time: Mapped[time] = mapped_column(Time, default=time(3, 0))
    hard_cutover_time: Mapped[time] = mapped_column(Time, default=time(5, 0))
    shortage_tolerance: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    unpaid_kitchen_minutes: Mapped[int] = mapped_column(Integer, default=30)
    require_car_plate: Mapped[bool] = mapped_column(Boolean, default=True)
    cashier_discount_limit: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    cashout_limit: Mapped[Decimal] = mapped_column(Money, default=Decimal("200"))
    waste_alert_limit: Mapped[Decimal] = mapped_column(Money, default=Decimal("30"))
    packaging_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str | None] = mapped_column(String(60), unique=True)
    employee_code: Mapped[str] = mapped_column(String(10), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(30))
    role: Mapped[str] = mapped_column(String(30))
    is_master: Mapped[bool] = mapped_column(Boolean, default=False)
    is_partner: Mapped[bool] = mapped_column(Boolean, default=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    pin_hash: Mapped[str | None] = mapped_column(String(255))
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(2), default="ar")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    stores: Mapped[list["UserStore"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserStore(Base):
    __tablename__ = "user_stores"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    user: Mapped[User] = relationship(back_populates="stores")


class Grant(Base):
    __tablename__ = "grants"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    right: Mapped[str] = mapped_column(String(60))
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))  # None = all stores
    max_amount: Mapped[Decimal | None] = mapped_column(Money)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    granted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))  # pos | kds | personal | print_bridge
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | approved | revoked
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    offline_alerted: Mapped[bool] = mapped_column(Boolean, default=False)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    method: Mapped[str] = mapped_column(String(20))  # password | pin
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


# --- Business days and shifts -------------------------------------------------

class BusinessDay(Base):
    __tablename__ = "business_days"
    __table_args__ = (UniqueConstraint("store_id", "business_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | closed | unclosed
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    late_alerted: Mapped[bool] = mapped_column(Boolean, default=False)


class Shift(Base):
    __tablename__ = "shifts"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="open")
    handover_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    handover_count: Mapped[Decimal | None] = mapped_column(Money)


# --- Catalogue ------------------------------------------------------------------

class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    name_ar: Mapped[str] = mapped_column(String(80))
    name_en: Mapped[str] = mapped_column(String(80))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    color: Mapped[str | None] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    price: Mapped[Decimal] = mapped_column(Money)
    channel_prices: Mapped[dict] = mapped_column(JSON, default=dict)  # {"talabat": "42.00"}
    station: Mapped[str] = mapped_column(String(30), default="kitchen")
    external_id: Mapped[str | None] = mapped_column(String(64))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# --- Orders, kitchen, payments, receipts ----------------------------------------

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    number: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20), default="in_store")
    dining: Mapped[str] = mapped_column(String(20), default="takeaway")
    car_plate: Mapped[str | None] = mapped_column(String(30))
    car_desc: Mapped[str | None] = mapped_column(String(80))
    external_order_id: Mapped[str | None] = mapped_column(String(80))
    customer_name: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    # draft | in_kitchen | paid | completed | cancelled | refunded | consumption
    status: Mapped[str] = mapped_column(String(20), default="draft")
    pending_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    subtotal: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    paid_total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    refunded_total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    waste_total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    beneficiary_id: Mapped[int | None] = mapped_column(ForeignKey("beneficiaries.id"))
    reprint_count: Mapped[int] = mapped_column(Integer, default=0)
    unpaid_alerted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    first_kitchen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)

    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", order_by="OrderLine.id")
    rounds: Mapped[list["KitchenRound"]] = relationship(back_populates="order", order_by="KitchenRound.round_no")
    payments: Mapped[list["Payment"]] = relationship(back_populates="order", order_by="Payment.id")


class OrderCounter(Base):
    __tablename__ = "order_counters"
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"), primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, default=0)


class OrderLine(Base):
    __tablename__ = "order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"))
    name_ar: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    qty: Mapped[Decimal] = mapped_column(Numeric(10, 3))
    unit_price: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)
    note: Mapped[str | None] = mapped_column(String(255))
    # active | pending_removal | removed | waste
    status: Mapped[str] = mapped_column(String(20), default="active")
    kitchen_round_id: Mapped[int | None] = mapped_column(ForeignKey("kitchen_rounds.id"))
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    waste_reason: Mapped[str | None] = mapped_column(String(255))

    order: Mapped[Order] = relationship(back_populates="lines")


class KitchenRound(Base):
    __tablename__ = "kitchen_rounds"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    round_no: Mapped[int] = mapped_column(Integer)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    # new | preparing | ready | done | cancelled
    status: Mapped[str] = mapped_column(String(20), default="new")
    status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    order: Mapped[Order] = relationship(back_populates="rounds")


class PrintJob(Base):
    __tablename__ = "print_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"))
    kitchen_round_id: Mapped[int | None] = mapped_column(ForeignKey("kitchen_rounds.id"))
    kind: Mapped[str] = mapped_column(String(20))  # kitchen | cancel | change | receipt | reprint
    station: Mapped[str] = mapped_column(String(30), default="kitchen")
    payload: Mapped[str] = mapped_column(Text)
    # queued | sent_to_printer | failed
    status: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Terminal(Base):
    __tablename__ = "terminals"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str] = mapped_column(String(40), default="Network International")
    tid: Mapped[str | None] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Payment(Base):
    """Immutable. Refunds and corrections are new rows with negative amounts."""
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # payment | refund | reversal
    method: Mapped[str] = mapped_column(String(20))  # cash | card | platform | bank
    amount: Mapped[Decimal] = mapped_column(Money)
    terminal_id: Mapped[int | None] = mapped_column(ForeignKey("terminals.id"))
    platform: Mapped[str | None] = mapped_column(String(20))
    reference: Mapped[str | None] = mapped_column(String(80))
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    approval_id: Mapped[int | None] = mapped_column(ForeignKey("approvals.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    order: Mapped[Order] = relationship(back_populates="payments")


class ReceiptSequence(Base):
    __tablename__ = "receipt_sequences"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    last_no: Mapped[int] = mapped_column(Integer, default=0)


class Receipt(Base):
    """Immutable, gapless per store."""
    __tablename__ = "receipts"
    __table_args__ = (UniqueConstraint("store_id", "receipt_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    receipt_no: Mapped[int] = mapped_column(Integer)
    receipt_number: Mapped[str] = mapped_column(String(30))
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # sale | refund | consumption
    total: Mapped[Decimal] = mapped_column(Money)
    vat: Mapped[Decimal] = mapped_column(Money)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    issued_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | approved | denied | void
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"))
    line_id: Mapped[int | None] = mapped_column(ForeignKey("order_lines.id"))
    movement_id: Mapped[int | None] = mapped_column(ForeignKey("cash_movements.id"))
    closing_id: Mapped[int | None] = mapped_column(ForeignKey("closings.id"))
    consumption_id: Mapped[int | None] = mapped_column(ForeignKey("consumption_entries.id"))
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    reason_code: Mapped[str | None] = mapped_column(String(40))
    reason_text: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    requested_device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    reminded: Mapped[bool] = mapped_column(Boolean, default=False)


# --- Consumption, suppliers, cash ------------------------------------------------

class Beneficiary(Base):
    __tablename__ = "beneficiaries"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))  # None = all stores
    kind: Mapped[str] = mapped_column(String(20), default="employee")  # employee | management | owner
    daily_allowance: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ConsumptionEntry(Base):
    __tablename__ = "consumption_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiaries.id"))
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"))
    type: Mapped[str] = mapped_column(String(20), default="employee_meal")
    amount: Mapped[Decimal] = mapped_column(Money)
    items_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="approved")  # approved | pending | denied
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    trn: Mapped[str | None] = mapped_column(String(30))
    phone: Mapped[str | None] = mapped_column(String(30))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class CashMovement(Base):
    """Every money-out or money-in that is not a sale. Amount never changes after insert."""
    __tablename__ = "cash_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    type: Mapped[str] = mapped_column(String(30))
    direction: Mapped[str] = mapped_column(String(5))  # out | in
    payment_method: Mapped[str] = mapped_column(String(10), default="cash")  # cash | card | bank
    amount: Mapped[Decimal] = mapped_column(Money)
    description: Mapped[str | None] = mapped_column(String(255))
    category: Mapped[str | None] = mapped_column(String(60))
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    invoice_no: Mapped[str | None] = mapped_column(String(60))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    invoice_total: Mapped[Decimal | None] = mapped_column(Money)
    vat_amount: Mapped[Decimal | None] = mapped_column(Money)
    person_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    person_name: Mapped[str | None] = mapped_column(String(120))
    # recorded | pending_approval | denied | unconfirmed | confirmed
    status: Mapped[str] = mapped_column(String(20), default="recorded")
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    photo_file_id: Mapped[str | None] = mapped_column(ForeignKey("files.id"))
    after_count: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Closing ------------------------------------------------------------------------

class Closing(Base):
    __tablename__ = "closings"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    business_day_id: Mapped[int] = mapped_column(ForeignKey("business_days.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("closings.id"))
    # draft | submitted_ok | submitted_shortage | submitted_surplus | acknowledged | superseded
    status: Mapped[str] = mapped_column(String(30), default="draft")
    opening_cash: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    counted_cash: Mapped[Decimal | None] = mapped_column(Money)
    count_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    counts_history: Mapped[list] = mapped_column(JSON, default=list)
    count_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    counted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    figures: Mapped[dict] = mapped_column(JSON, default=dict)  # snapshot at submit
    expected_cash: Mapped[Decimal | None] = mapped_column(Money)
    variance: Mapped[Decimal | None] = mapped_column(Money)
    net_sales: Mapped[Decimal | None] = mapped_column(Money)
    declared_net_sales: Mapped[Decimal | None] = mapped_column(Money)
    explanation: Mapped[str | None] = mapped_column(Text)
    packaging: Mapped[dict] = mapped_column(JSON, default=dict)
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ack_note: Mapped[str | None] = mapped_column(Text)


class ZReport(Base):
    __tablename__ = "z_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    closing_id: Mapped[int] = mapped_column(ForeignKey("closings.id"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    terminal_id: Mapped[int] = mapped_column(ForeignKey("terminals.id"))
    batch_no: Mapped[str | None] = mapped_column(String(40))
    txn_count: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[Decimal] = mapped_column(Money)
    photo_file_id: Mapped[str | None] = mapped_column(ForeignKey("files.id"))
    entered_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlatformTotal(Base):
    __tablename__ = "platform_totals"
    id: Mapped[int] = mapped_column(primary_key=True)
    closing_id: Mapped[int] = mapped_column(ForeignKey("closings.id"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    platform: Mapped[str] = mapped_column(String(20))
    order_count: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[Decimal] = mapped_column(Money)
    photo_file_id: Mapped[str | None] = mapped_column(ForeignKey("files.id"))
    entered_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Alerts, audit, files, integrations -------------------------------------------

class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"), index=True)
    level: Mapped[str] = mapped_column(String(20))
    type: Mapped[str] = mapped_column(String(50))
    title_ar: Mapped[str] = mapped_column(String(255))
    title_en: Mapped[str] = mapped_column(String(255))
    body_ar: Mapped[str | None] = mapped_column(Text)
    body_en: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    group_key: Mapped[str | None] = mapped_column(String(120), index=True)
    count: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ack_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ack_note: Mapped[str | None] = mapped_column(Text)
    telegram_sent: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditEvent(Base):
    """Append-only (enforced by a database trigger). Hash-chained per chain."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    chain: Mapped[str] = mapped_column(String(30), index=True)
    seq: Mapped[int] = mapped_column(BigInteger)
    event_type: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64), index=True)
    store_id: Mapped[int | None] = mapped_column(Integer, index=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    actor_name: Mapped[str | None] = mapped_column(String(120))
    actor_role: Mapped[str | None] = mapped_column(String(30))
    device_id: Mapped[int | None] = mapped_column(Integer)
    session_id: Mapped[str | None] = mapped_column(String(36))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    ts_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    business_date: Mapped[date | None] = mapped_column(Date)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    amount: Mapped[Decimal | None] = mapped_column(Money)
    reason: Mapped[str | None] = mapped_column(Text)
    approval_id: Mapped[int | None] = mapped_column(Integer)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class AuditHead(Base):
    __tablename__ = "audit_heads"
    chain: Mapped[str] = mapped_column(String(30), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, default=0)
    hash: Mapped[str] = mapped_column(String(64), default="0" * 64)


class FileObj(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(255))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExtReceipt(Base):
    """Receipt mirrored from Loyverse (read-only sync)."""
    __tablename__ = "ext_receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_number: Mapped[str] = mapped_column(String(40), unique=True)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"), index=True)
    ext_store_id: Mapped[str | None] = mapped_column(String(64))
    pos_device_id: Mapped[str | None] = mapped_column(String(64))
    device_prefix: Mapped[str | None] = mapped_column(String(10), index=True)
    seq_no: Mapped[int | None] = mapped_column(Integer)
    employee_id: Mapped[str | None] = mapped_column(String(64))
    employee_name: Mapped[str | None] = mapped_column(String(120))
    receipt_type: Mapped[str] = mapped_column(String(10))  # SALE | REFUND
    refund_for: Mapped[str | None] = mapped_column(String(40))
    receipt_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total: Mapped[Decimal] = mapped_column(Money)
    discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    tax: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    cash_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    card_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    other_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    payments: Mapped[list] = mapped_column(JSON, default=list)
    line_items: Mapped[list] = mapped_column(JSON, default=list)
    dining_option: Mapped[str | None] = mapped_column(String(60))
    business_date: Mapped[date | None] = mapped_column(Date, index=True)
    alerted: Mapped[dict] = mapped_column(JSON, default=dict)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExtRef(Base):
    """Other Loyverse objects (employees, POS devices, stores, payment types)."""
    __tablename__ = "ext_refs"
    __table_args__ = (UniqueConstraint("kind", "ext_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    ext_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(String(160))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
