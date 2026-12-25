"""Work that happens on a timer. Run `python -m app.jobs` once a day from the system scheduler."""
import csv
import io
import logging
from datetime import date, timedelta

from sqlalchemy import select, text

from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError
from app.gym import router as gym
from app.modules import service as modules
from app.providers import registry
from app.reports.models import ReportSchedule
from app.reports.router import present, run as run_report
from app.salon import router as salon
from app.tenants.models import Tenant
from app.users.models import User

PERIODS = {"daily": 1, "weekly": 7, "monthly": 30}


def tenants() -> list:
    with session_scope() as db:  # sign-in records are the one tenant list readable without a tenant
        return list(db.scalars(text("SELECT DISTINCT tenant_id FROM identities")))


def send_reports(tenant_id, today: date) -> int:
    sent = 0
    with session_scope(tenant_id) as db:
        tenant = db.get(Tenant, tenant_id)
        if tenant is None or tenant.status != "active":
            return 0
        for s in db.scalars(select(ReportSchedule).where(ReportSchedule.next_on <= today).with_for_update()):
            days = PERIODS[s.frequency]
            s.next_on = today + timedelta(days=days)
            user = db.get(User, s.user_id)
            if user is None or user.status != "active":
                continue
            params = {k: v for k, v in s.params.items() if k in ("group", "then")}
            try:
                data = run_report(db, Ctx(tenant_id, s.user_id, None, None), s.report, today - timedelta(days=days),
                                  today - timedelta(days=1), permission="reports.export", **params)
            except AppError as error:  # they may no longer see it
                logging.warning("report schedule %s skipped: %s", s.id, error)
                continue
            shown = present(db, tenant_id, data)
            out = io.StringIO()
            writer = csv.writer(out)
            writer.writerow([c["label"] for c in shown["columns"]])
            writer.writerows([r.get(c["key"], "") for c in shown["columns"]] for r in shown["rows"])
            registry.email().send(s.email, s.name, out.getvalue())
            sent += 1
    return sent


def send_reminders(tenant_id, today: date) -> int:
    with session_scope(tenant_id) as db:
        tenant = db.get(Tenant, tenant_id)
        if tenant is None or tenant.status != "active":
            return 0
        active = modules.active_keys(db)
        return ((salon.remind(db, tenant_id) if "salon" in active else 0)
                + (gym.remind(db, tenant_id, today) if "gym" in active else 0))


def run(today: date | None = None) -> int:
    today = today or date.today()
    total = 0
    for tenant_id in tenants():
        try:
            total += send_reports(tenant_id, today)
            total += send_reminders(tenant_id, today)
        except Exception:  # one business's trouble must not stop the others
            logging.exception("jobs failed for tenant %s", tenant_id)
    return total


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logging.info("sent %s message(s)", run())
