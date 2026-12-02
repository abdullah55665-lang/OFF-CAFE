"""Rights: role templates for operational rights, Master Owner grants for the rest (D-9)."""
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..enums import GRANTABLE_RIGHTS, ROLE_TEMPLATES
from ..models import Grant, User, UserStore


def user_store_ids(db: Session, user: User) -> set[int]:
    if user.is_master:
        from ..models import Store

        return set(db.execute(select(Store.id)).scalars())
    return set(db.execute(select(UserStore.store_id).where(UserStore.user_id == user.id)).scalars())


def active_grants(db: Session, user: User, right: str | None = None) -> list[Grant]:
    now = datetime.now(UTC)
    q = select(Grant).where(
        Grant.user_id == user.id,
        Grant.revoked_at.is_(None),
        or_(Grant.expires_at.is_(None), Grant.expires_at > now),
    )
    if right:
        q = q.where(Grant.right == right)
    return list(db.execute(q).scalars())


def has_right(db: Session, user: User | None, right: str, store_id: int | None = None,
              amount: Decimal | None = None) -> bool:
    if user is None or not user.active:
        return False
    if user.is_master:
        return True
    if right not in GRANTABLE_RIGHTS:
        if right not in ROLE_TEMPLATES.get(user.role, set()):
            return False
        return store_id is None or store_id in user_store_ids(db, user)
    for g in active_grants(db, user, right):
        if g.store_id is not None and store_id is not None and g.store_id != store_id:
            continue
        if g.store_id is not None and store_id is None:
            continue
        if amount is not None and g.max_amount is not None and Decimal(amount) > g.max_amount:
            continue
        return True
    return False


def require(db: Session, user: User | None, right: str, store_id: int | None = None,
            amount: Decimal | None = None) -> None:
    if not has_right(db, user, right, store_id, amount):
        raise HTTPException(status_code=403, detail={
            "code": "forbidden", "right": right,
            "ar": "ليس لديك صلاحية لهذا الإجراء", "en": "You do not have the right to do this",
        })


def rights_summary(db: Session, user: User) -> dict:
    """Rights per store, for the UI to show/hide actions (the server still checks every call)."""
    stores = user_store_ids(db, user)
    template = ROLE_TEMPLATES.get(user.role, set()) if not user.is_master else set(ROLE_TEMPLATES["master"])
    result: dict[str, list[str]] = {}
    grants = active_grants(db, user) if not user.is_master else []
    for sid in stores:
        rights = set(template)
        for g in grants:
            if g.store_id in (None, sid):
                rights.add(g.right)
        result[str(sid)] = sorted(rights)
    return result


def approvers_for(db: Session, right: str, store_id: int, amount: Decimal | None) -> list[User]:
    users = db.execute(select(User).where(User.active.is_(True))).scalars().all()
    return [u for u in users if has_right(db, u, right, store_id, amount)]
