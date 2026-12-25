from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.customers import service as loyalty
from app.org.models import Register
from app.payments import service
from app.payments.models import Authorisation, GiftCard, Payment, Refund
from app.pos import devices
from app.sales import ingest
from app.tenants.models import Tenant

router = APIRouter(tags=["payments"])

Amount = Field(gt=0, max_digits=19, decimal_places=4)


class Received(BaseModel):
    """Money taken for something other than the sale being made. The id makes a resend harmless."""
    id: UUID
    method: str = Field(min_length=1, max_length=50)
    amount: Decimal = Amount
    reference: str = Field("", max_length=100)


class TillReceived(Received):
    cashier_id: UUID


class Authorise(BaseModel):
    id: UUID
    method: Literal["terminal", "gift_card", "credit"]
    amount: Decimal = Amount
    cashier_id: UUID
    code: str = Field("", max_length=40)
    customer_id: UUID | None = None
    simulate: Literal["approve", "decline", "timeout"] = "approve"  # what the simulated terminal does


def till_guard(db, till: devices.Till, cashier_id: UUID):
    """The register, after checking the till and the cashier may take money now."""
    if till.revoked:
        raise AppError(401, "device_revoked", "This till has been switched off by an administrator")
    if not ingest.may(db, till.tenant_id, cashier_id, "sales.create", access.Scope("register", till.register_id)):
        raise AppError(403, "forbidden", "This cashier may not take payments on this till")
    return db.get(Register, till.register_id)


def check_method(db, branch_id, method: str) -> None:
    """For money taken outside a sale, where refusing is still possible."""
    if method in service.AUTHORISED or not service.enabled(db, branch_id, method):
        raise AppError(422, "validation_error", "That payment method cannot be used here")


@router.post("/pos/authorisations")
def authorise(data: Authorise, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        register = till_guard(db, till, data.cashier_id)
        service.lock(db, data.id)
        auth = db.scalar(select(Authorisation).where(Authorisation.id == data.id))
        if auth:
            if auth.method != data.method or auth.amount != data.amount:
                raise AppError(409, "id_used", "That payment ID was already used for something else")
        else:
            if not service.enabled(db, register.branch_id, data.method):
                raise AppError(422, "validation_error", "That payment method is not switched on")
            account, status = None, "approved"
            if data.method == "terminal":
                status = {"approve": "approved", "decline": "declined", "timeout": "pending"}[data.simulate]
            else:
                if data.method == "gift_card":
                    card = service.card_by_code(db, data.code)
                    account = card and card.id
                else:
                    customer = data.customer_id and loyalty.resolve(db, data.customer_id)
                    account = customer and customer.id
                if account:
                    service.lock(db, account)  # two tills, one balance
                if not account or service.value_of(db, account) < data.amount:
                    status = "declined"
                else:
                    service.add_value(db, till.tenant_id, account, -data.amount, data.id)
            auth = Authorisation(id=data.id, tenant_id=till.tenant_id, device_id=till.device_id, method=data.method,
                                 amount=data.amount, status=status, account_id=account)
            db.add(auth)
        return _state(auth)


def _state(auth: Authorisation) -> dict:
    return {"id": auth.id, "status": auth.status, "simulated": auth.method == "terminal"}


def _own(db, till, id: UUID) -> Authorisation:
    auth = db.get(Authorisation, id, with_for_update=True)
    if auth is None or auth.device_id != till.device_id:
        raise not_found()
    return auth


@router.get("/pos/authorisations/{id}")
def authorisation(id: UUID, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        auth = _own(db, till, id)
        if auth.status == "pending":  # the simulator confirms on asking again, as after a lost reply
            auth.status = "approved"
        return _state(auth)


@router.post("/pos/authorisations/{id}/reverse")
def reverse(id: UUID, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        auth = _own(db, till, id)
        service.reverse(db, auth)
        return _state(auth)


class Issue(TillReceived):
    code: str = Field("", max_length=40)  # set to top up an existing card


def _card_state(db, tenant_id, card: GiftCard) -> dict:
    return {"code": card.code, "balance": service.money(db, tenant_id, service.value_of(db, card.id))}


@router.post("/pos/gift-cards")
def issue(data: Issue, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        register = till_guard(db, till, data.cashier_id)
        service.lock(db, data.id)
        earlier = db.scalar(select(Payment).where(Payment.id == data.id))
        if earlier:
            return _card_state(db, till.tenant_id, db.get(GiftCard, earlier.account_id))
        check_method(db, register.branch_id, data.method)
        if data.code:
            card = service.card_by_code(db, data.code)
            if card is None:
                raise not_found()
        else:
            card = GiftCard(tenant_id=till.tenant_id, code=service.new_code())
            db.add(card)
            db.flush()
        service.receive(db, till.tenant_id, id=data.id, method=data.method, amount=data.amount,
                        branch_id=register.branch_id, register_id=register.id, received_by=data.cashier_id,
                        reference=data.reference, account_id=card.id)
        service.add_value(db, till.tenant_id, card.id, data.amount, data.id)
        return _card_state(db, till.tenant_id, card)


@router.get("/pos/gift-cards/{code}")
def gift_card(code: str, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        card = None if till.revoked else service.card_by_code(db, code)
        if card is None:
            raise not_found()
        return _card_state(db, till.tenant_id, card)


@router.post("/pos/customers/{id}/topup")
def top_up(id: UUID, data: TillReceived, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        register = till_guard(db, till, data.cashier_id)
        service.lock(db, data.id)
        found = loyalty.resolve(db, id)
        if found is None:
            raise not_found()
        id = found.id
        if not db.scalar(select(Payment.id).where(Payment.id == data.id)):
            check_method(db, register.branch_id, data.method)
            service.receive(db, till.tenant_id, id=data.id, method=data.method, amount=data.amount,
                            branch_id=register.branch_id, register_id=register.id, received_by=data.cashier_id,
                            reference=data.reference, account_id=id)
            service.add_value(db, till.tenant_id, id, data.amount, data.id)
        return {"balance": service.money(db, till.tenant_id, service.value_of(db, id))}


@router.get("/payments/report")
def report(ctx: CurrentCtx, db: Db, from_date: date | None = None, to_date: date | None = None):
    allowed = access.allowed_ids(db, ctx, "payments.view", "branch")
    if allowed == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    zone = ZoneInfo(db.get(Tenant, ctx.tenant_id).timezone)
    totals, items = {}, []

    def rows(model):
        query = select(model).order_by(model.created_at.desc())
        if allowed is not None:
            query = query.where(model.branch_id.in_(allowed))
        for row in db.scalars(query.limit(5000)):
            day = row.created_at.astimezone(zone).date()
            if not (from_date and day < from_date) and not (to_date and day > to_date):
                yield day, row

    for day, p in rows(Payment):
        count, amount, fee, back = totals.get((day, p.method), (0, Decimal(0), Decimal(0), Decimal(0)))
        totals[day, p.method] = (count + 1, amount + p.amount, fee + p.fee, back)
        items.append({"id": p.id, "at": p.created_at, "method": p.method,
                      "amount": service.money(db, ctx.tenant_id, p.amount), "reference": p.reference})
    for day, r in rows(Refund):
        count, amount, fee, back = totals.get((day, r.method), (0, Decimal(0), Decimal(0), Decimal(0)))
        totals[day, r.method] = (count, amount, fee, back + r.amount)
    cash = lambda value: service.money(db, ctx.tenant_id, value)  # noqa: E731
    return {"rows": [{"day": day, "method": method, "count": count, "amount": cash(amount), "fee": cash(fee),
                      "refunded": cash(back)}
                     for (day, method), (count, amount, fee, back) in sorted(totals.items(), reverse=True)],
            "items": items}
