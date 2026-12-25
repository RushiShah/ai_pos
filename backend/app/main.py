from zoneinfo import available_timezones

from fastapi import APIRouter, FastAPI
from sqlalchemy import text

from app.access import router as access
from app.approvals import router as approvals
from app.audit import router as audit
from app.auth import router as auth
from app.auth import sso
from app.customers import router as customers
from app.catalog import csvio, pricing
from app.catalog import router as catalog
from app.core import errors, reference
from app.core.config import settings
from app.core.db import session_scope
from app.finance import router as finance
from app.modules import router as modules
from app.org import router as org
from app.promotions import router as promotions
from app.pos import router as pos
from app.providers import registry
from app.providers import router as dev
from app.payments import router as payments
from app.purchasing import router as purchasing
from app.reports import router as reports
from app.restaurant import router as restaurant
from app.gym import router as gym
from app.pharmacy import router as pharmacy
from app.repair import router as repair
from app.salon import router as salon
from app.wholesale import router as wholesale
from app.returns import router as returns
from app.sales import documents
from app.sales import router as sales
from app.settings_ import router as settings_routes
from app.shifts import router as shifts
from app.staff import router as staff
from app.stock import operations as stock_operations
from app.stock import router as stock
from app.tax import router as tax
from app.tenants import router as tenants
from app.users import router as users

API = "/api/v1"


def create_app() -> FastAPI:
    registry.check(settings)
    app = FastAPI(title="POS platform", docs_url=f"{API}/docs", openapi_url=f"{API}/openapi.json")
    errors.install(app)

    health = APIRouter()

    @health.get("/health")
    def check():
        with session_scope() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @health.get("/reference")
    def reference_lists():
        return {"countries": sorted(reference.COUNTRIES), "currencies": sorted(reference.CURRENCIES),
                "timezones": sorted(available_timezones()), "sso_simulated": sso.enabled()}

    app.include_router(health, prefix=API)
    for module in (auth, access, org, tenants, users, approvals, dev, settings_routes, modules, audit, tax, csvio, pricing, catalog, stock, customers, promotions, pos, sales, documents, payments, shifts, returns, stock_operations, purchasing, staff, finance, reports, restaurant, salon, gym, repair, pharmacy, wholesale):
        app.include_router(module.router, prefix=API)
    app.include_router(auth.account, prefix=API)
    return app
