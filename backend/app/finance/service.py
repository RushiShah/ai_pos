"""Closed periods, account balances and the journal derived from what happened."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.reference import minor_units
from app.finance.models import (AccountTransfer, Expense, ExpenseCategory, MoneyAccount, PeriodClose, Settlement)
from app.payments.models import Payment, Refund
from app.purchasing.models import PurchaseReturn, SupplierInvoice, SupplierPayment
from app.returns.models import Return
from app.sales.models import Sale
from app.settings_ import registry, service as settings
from app.tenants.models import Tenant

ZERO = Decimal(0)
ACCOUNTS = {
    "cash": "1000 Cash", "card": "1010 Card clearing", "bank": "1020 Bank", "other_money": "1030 Other money",
    "receivable": "1100 Accounts receivable", "inventory": "1200 Inventory", "input_tax": "1300 Tax recoverable",
    "payable": "2000 Accounts payable", "tax": "2100 Tax payable", "liability": "2200 Customer credit and deposits",
    "exchange": "2300 Exchange clearing", "sales": "4000 Sales", "returns": "4100 Sales returns",
    "rounding": "4900 Rounding", "fees": "6000 Payment fees",
}


def _check_accounts(db, ctx, value: dict) -> None:
    if set(value) - set(ACCOUNTS) or any(not v.strip() or len(v) > 60 for v in value.values()):
        raise AppError(422, "validation_error", "Unknown account key, or an empty account name")


registry.define("finance.accounts", dict[str, str], {}, ["tenant"], check=_check_accounts)


def zone(db: Session, tenant_id) -> ZoneInfo:
    return ZoneInfo(db.get(Tenant, tenant_id).timezone)


def closed_through(db: Session) -> date | None:
    return db.scalar(select(PeriodClose.through).order_by(PeriodClose.created_at.desc()).limit(1))


def check_open(db: Session, day: date) -> None:
    through = closed_through(db)
    if through and day <= through:
        raise AppError(422, "period_closed", f"The books are closed up to {through.isoformat()}")


def balance(db: Session, account: MoneyAccount) -> Decimal:
    def total(column, where):
        return db.scalar(select(func.coalesce(func.sum(column), 0)).where(where))

    return (account.opening_balance
            + total(AccountTransfer.amount, AccountTransfer.to_id == account.id)
            - total(AccountTransfer.amount, AccountTransfer.from_id == account.id)
            + total(Settlement.received, Settlement.account_id == account.id)
            - total(Expense.amount, Expense.account_id == account.id)
            - total(SupplierPayment.amount, SupplierPayment.account_id == account.id))


def span(db: Session, tenant_id, start: date, end: date) -> tuple[datetime, datetime]:
    """The instants covering local days start to end."""
    tz = zone(db, tenant_id)
    return (datetime.combine(start, time(), tz).astimezone(timezone.utc),
            datetime.combine(end + timedelta(days=1), time(), tz).astimezone(timezone.utc))


def taken(db: Session, tenant_id, method: str, start: date, end: date) -> Decimal:
    """What a method should have paid out: received, less refunds and fees."""
    low, high = span(db, tenant_id, start, end)

    def total(model, column):
        return db.scalar(select(func.coalesce(func.sum(column), 0)).where(
            model.method == method, model.created_at >= low, model.created_at < high))

    return total(Payment, Payment.amount) - total(Payment, Payment.fee) - total(Refund, Refund.amount)


def journal(db: Session, tenant_id, start: date, end: date):
    """(date, entry, description, account, debit, credit). Every entry balances."""
    names = ACCOUNTS | settings.get(db, "finance.accounts")
    low, high = span(db, tenant_id, start, end)
    tz = zone(db, tenant_id)
    unit = Decimal(1).scaleb(-minor_units(db.get(Tenant, tenant_id).currency))

    def money_account(method: str) -> str:
        if method in ("gift_card", "credit"):
            return names["liability"]
        if method == "exchange":
            return names["exchange"]
        return names.get({"qr": "bank", "terminal": "card"}.get(method, method), names["other_money"])

    def entry(at: date, ref: str, description: str, pairs):
        """pairs: (account, amount) with debits positive and credits negative."""
        for account, amount in pairs:
            if amount:
                yield [at.isoformat(), ref, description, account,
                       f"{amount:.{-unit.as_tuple().exponent}f}" if amount > 0 else "",
                       f"{-amount:.{-unit.as_tuple().exponent}f}" if amount < 0 else ""]

    def within(model, column=None):
        column = column if column is not None else model.created_at
        return db.scalars(select(model).where(column >= low, column < high).order_by(column, model.id))

    def sale_tax(sale) -> Decimal:
        return sum((Decimal(v) for v in sale.payload["totals"]["taxes"].values()), ZERO)

    for s in within(Sale, Sale.sold_at):
        tax, net = sale_tax(s), Decimal(s.payload["totals"]["net"])
        yield from entry(s.sold_at.astimezone(tz).date(), s.number, "Sale", [
            (names["receivable"], s.total), (names["sales"], -net), (names["tax"], -tax),
            (names["rounding"], -(s.total - net - tax))])
    for p in within(Payment):
        credit = names["receivable"] if p.sale_id else names["liability"]
        yield from entry(p.created_at.astimezone(tz).date(), f"PAY-{p.id}", f"Payment by {p.method}", [
            (money_account(p.method), p.amount - p.fee), (names["fees"], p.fee), (credit, -p.amount)])
    for r in within(Return):
        sale = db.get(Sale, r.sale_id)
        tax = (sale_tax(sale) * r.total / sale.total).quantize(unit, ROUND_HALF_UP) if sale.total else ZERO
        yield from entry(r.created_at.astimezone(tz).date(), r.number, "Return", [
            (names["returns"], r.total - tax), (names["tax"], tax), (names["receivable"], -r.total)])
    for r in within(Refund):
        debit = names["receivable"] if r.sale_id else names["liability"]
        yield from entry(r.created_at.astimezone(tz).date(), f"REF-{r.id}", f"Refund by {r.method}", [
            (debit, r.amount), (money_account(r.method), -r.amount)])
    for i in db.scalars(select(SupplierInvoice).where(SupplierInvoice.status.in_(("matched", "approved")),
                                                      SupplierInvoice.invoice_date >= start,
                                                      SupplierInvoice.invoice_date <= end)):
        yield from entry(i.invoice_date, f"BILL-{i.number}", "Supplier invoice",
                         [(names["inventory"], i.total), (names["payable"], -i.total)])
    accounts = {a.id: a for a in db.scalars(select(MoneyAccount))}
    for p in db.scalars(select(SupplierPayment).where(SupplierPayment.paid_on >= start, SupplierPayment.paid_on <= end)):
        yield from entry(p.paid_on, f"SPAY-{p.id}", "Supplier payment",
                         [(names["payable"], p.amount), (money_account(p.method), -p.amount)])
    for r in within(PurchaseReturn):
        yield from entry(r.created_at.astimezone(tz).date(), r.number, "Return to supplier",
                         [(names["payable"], r.total), (names["inventory"], -r.total)])
    categories = {c.id: c for c in db.scalars(select(ExpenseCategory))}
    for e in db.scalars(select(Expense).where(Expense.spent_on >= start, Expense.spent_on <= end)):
        paid_from = accounts.get(e.account_id)
        credit = names["payable"] if paid_from is None else names["cash" if paid_from.kind == "cash" else "bank"]
        yield from entry(e.spent_on, f"EXP-{e.id}", "Expense" if e.amount > 0 else "Expense reversed", [
            (categories[e.category_id].account, e.amount - e.tax_amount), (names["input_tax"], e.tax_amount),
            (credit, -e.amount)])
