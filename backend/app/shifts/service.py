"""What should be in the drawer, and why."""
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.org.models import Branch, Register
from app.payments.models import Payment, Refund
from app.payments.service import money
from app.sales.models import Sale
from app.settings_ import registry, service as settings
from app.shifts.models import CashMovement, Shift
from app.users.models import User

SIGNS = {"in": 1, "paid_in": 1, "out": -1, "paid_out": -1, "drawer": 0}

registry.define("pos.require_shift", bool, True, ["tenant", "branch"])
registry.define("pos.blind_count", bool, True, ["tenant", "branch"])


def current(db: Session, register_id: UUID) -> Shift | None:
    return db.scalar(select(Shift).where(Shift.register_id == register_id, Shift.closed_at.is_(None))
                     .order_by(Shift.opened_at.desc(), Shift.id.desc()).limit(1))


def used_on(db: Session, register_id: UUID) -> bool:
    return db.scalar(select(Shift.id).where(Shift.register_id == register_id).limit(1)) is not None


def _cash(db: Session, shift: Shift) -> Decimal:
    taken = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0))
                      .where(Payment.shift_id == shift.id, Payment.method == "cash"))
    moved = db.execute(select(CashMovement.kind, func.sum(CashMovement.amount))
                       .where(CashMovement.shift_id == shift.id).group_by(CashMovement.kind))
    refunded = db.scalar(select(func.coalesce(func.sum(Refund.amount), 0))
                         .where(Refund.shift_id == shift.id, Refund.method == "cash"))
    return shift.opening_float + taken - refunded + sum((SIGNS[kind] * total for kind, total in moved), Decimal(0))


def close(db: Session, shift: Shift, *, by: UUID, at, counted: Decimal, note: str) -> None:
    shift.closed_by, shift.closed_at, shift.counted, shift.note = by, at, counted, note
    shift.expected_at_close = _cash(db, shift)


def _name(db: Session, user_id) -> str | None:
    user = user_id and db.get(User, user_id)
    return user.name if user else None


def summary(db: Session, shift: Shift) -> dict:
    cash = lambda v: None if v is None else money(db, shift.tenant_id, v)  # noqa: E731
    expected = _cash(db, shift)
    difference = None if shift.counted is None else shift.counted - expected
    return {
        "id": shift.id, "branch_id": shift.branch_id, "branch": db.get(Branch, shift.branch_id).name,
        "register": db.get(Register, shift.register_id).name,
        "opened_by": _name(db, shift.opened_by), "opened_at": shift.opened_at,
        "opening_float": cash(shift.opening_float),
        "closed_by": _name(db, shift.closed_by), "closed_at": shift.closed_at, "counted": cash(shift.counted),
        "expected": cash(expected), "expected_at_close": cash(shift.expected_at_close), "difference": cash(difference),
        "changed": shift.expected_at_close is not None and shift.expected_at_close != expected,
        "note": shift.note, "approved_by": _name(db, shift.approved_by), "approved_at": shift.approved_at,
    }


def hide_expected(db: Session, shift: Shift, out: dict) -> dict:
    """While a blind count is still to be made, leave out everything the expected cash could be worked out from."""
    if shift.closed_at is None and settings.get(db, "pos.blind_count", branch_id=shift.branch_id):
        out["expected"] = None
        if "payments" in out:
            out.update(payments=[], refunds=[], by_cashier=[], sales={**out["sales"], "total": None})
    return out


def report(db: Session, shift: Shift) -> dict:
    """The interim (X) report while open, the closing (Z) report afterwards."""
    cash = lambda v: money(db, shift.tenant_id, v)  # noqa: E731
    by_method = db.execute(select(Payment.method, func.sum(Payment.amount), func.count())
                           .where(Payment.shift_id == shift.id).group_by(Payment.method).order_by(Payment.method))
    refunds = db.execute(select(Refund.method, func.sum(Refund.amount), func.count())
                         .where(Refund.shift_id == shift.id).group_by(Refund.method).order_by(Refund.method))
    by_cashier = db.execute(select(User.name, func.count(), func.sum(Sale.total))
                            .join(User, User.id == Sale.cashier_id).where(Sale.shift_id == shift.id)
                            .group_by(User.id, User.name).order_by(User.name)).all()
    movements = db.scalars(select(CashMovement).where(CashMovement.shift_id == shift.id)
                           .order_by(CashMovement.made_at, CashMovement.id)).all()
    moved = {kind: sum((m.amount for m in movements if m.kind == kind), Decimal(0)) for kind in SIGNS}
    return {
        **summary(db, shift),
        "payments": [{"method": m, "amount": cash(a), "count": c} for m, a, c in by_method],
        "refunds": [{"method": m, "amount": cash(a), "count": c} for m, a, c in refunds],
        "sales": {"count": sum(c for _, c, _ in by_cashier),
                  "total": cash(sum((t for _, _, t in by_cashier), Decimal(0)))},
        "by_cashier": [{"name": n, "count": c, "total": cash(t)} for n, c, t in by_cashier],
        "cash_in": cash(moved["in"]), "paid_in": cash(moved["paid_in"]), "cash_out": cash(moved["out"]),
        "paid_out": cash(moved["paid_out"]), "drawer_opens": sum(m.kind == "drawer" for m in movements),
        "movements": [{"kind": m.kind, "amount": cash(m.amount), "reason": m.reason, "by": _name(db, m.made_by),
                       "at": m.made_at} for m in movements],
    }
