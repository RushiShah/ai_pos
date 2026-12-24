from fastapi import APIRouter, FastAPI
from sqlalchemy import text

from app.access import router as access
from app.auth import router as auth
from app.core import errors
from app.core.db import session_scope

API = "/api/v1"


def create_app() -> FastAPI:
    app = FastAPI(title="POS platform", docs_url=f"{API}/docs", openapi_url=f"{API}/openapi.json")
    errors.install(app)

    health = APIRouter()

    @health.get("/health")
    def check():
        with session_scope() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    app.include_router(health, prefix=API)
    for module in (auth, access):
        app.include_router(module.router, prefix=API)
    return app
