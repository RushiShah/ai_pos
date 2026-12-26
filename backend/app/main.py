import logging
import os
import secrets
from typing import Annotated
from zoneinfo import available_timezones

from fastapi import APIRouter, FastAPI, Header
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.access import router as access
from app.approvals import router as approvals
from app.audit import router as audit
from app.auth import router as auth
from app.auth import sso
from app.customers import router as customers
from app.catalog import csvio, pricing
from app.catalog import router as catalog
from app.core import errors, hardening, monitoring, ratelimit, reference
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
from app.records import router as records
from app.connectors import router as connectors
from app.government import router as government
from app.hardware import router as hardware
from app.hotel import router as hotel
from app.consignment import router as consignment
from app.portal import router as portal
from app.reports import router as reports
from app.restaurant import router as restaurant
from app.gym import router as gym
from app.pharmacy import router as pharmacy
from app.repair import router as repair
from app.salon import router as salon
from app.wholesale import router as wholesale
from app.ai import router as ai
from app.integrations import router as integrations
from app.notify import router as notify
from app.localization import router as localization
from app.orders import router as orders
from app.platform import router as platform
from app.subscriptions import router as subscriptions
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
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app.add_middleware(hardening.Hardening)

    health = APIRouter()

    @health.get("/health")
    def check():
        with session_scope() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @health.get("/ready")
    def ready():
        """Whether this instance can serve: for a load balancer. 503 until both answer."""
        state = {"database": "ok", "redis": "ok"}
        try:
            with session_scope() as db:
                db.execute(text("SELECT 1"))
        except Exception:
            state["database"] = "unreachable"
        try:
            ratelimit.ping()
        except Exception:
            state["redis"] = "unreachable"
        return JSONResponse(state, status_code=200 if set(state.values()) == {"ok"} else 503)

    @health.get("/reference")
    def reference_lists():
        return {"countries": sorted(reference.COUNTRIES), "currencies": sorted(reference.CURRENCIES),
                "timezones": sorted(available_timezones()), "sso_simulated": sso.enabled()}

    @health.get("/metrics")
    def metrics(authorization: Annotated[str, Header()] = ""):
        """For a monitoring system. Off unless METRICS_TOKEN is set."""
        token = os.environ.get("METRICS_TOKEN", "")
        if not token or not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise errors.AppError(401, "unauthorised", "Not allowed")
        return PlainTextResponse(monitoring.metrics())

    app.include_router(health, prefix=API)
    for module in (connectors, government, hardware, records, hotel, consignment, portal, auth, access, org, tenants, users, approvals, dev, settings_routes, modules, audit, tax, csvio, pricing, catalog, stock, customers, promotions, pos, sales, documents, payments, shifts, returns, stock_operations, purchasing, staff, finance, reports, restaurant, salon, gym, repair, pharmacy, wholesale, orders, notify, integrations, ai, subscriptions, platform, localization):
        app.include_router(module.router, prefix=API)
    app.include_router(auth.account, prefix=API)
    return app
