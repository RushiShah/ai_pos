import os
from pathlib import Path

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "postgresql+psycopg://pos_app:pos_app_dev@127.0.0.1:5439/pos_test"
os.environ["OWNER_DATABASE_URL"] = "postgresql+psycopg://pos_owner:pos_owner_dev@127.0.0.1:5439/pos_test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6380/1"

import pytest
import redis
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def owner_engine():
    engine = create_engine(os.environ["OWNER_DATABASE_URL"])
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("GRANT USAGE ON SCHEMA public TO pos_app"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def db_reset(owner_engine):
    with owner_engine.begin() as c:
        tables = c.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"
        )).scalars().all()
        if tables:
            c.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    redis.Redis.from_url(os.environ["REDIS_URL"]).flushdb()
    yield


@pytest.fixture(scope="session")
def app(owner_engine):
    from app.main import create_app

    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


PASSWORD = "correct horse battery"


def signup_body(email="owner@a.com", **overrides):
    return {
        "business_name": "Acme", "owner_name": "Olive Owner", "email": email, "password": PASSWORD,
        "country": "KE", "currency": "KES", "locale": "en-KE", "timezone": "Africa/Nairobi",
        "business_type": "retail", **overrides,
    }


@pytest.fixture
def signup(app):
    """Return a signed-in API client with .user and .tenant."""
    def make(email="owner@a.com", **overrides):
        c = TestClient(app)
        r = c.post("/api/v1/auth/signup", json=signup_body(email, **overrides))
        assert r.status_code == 201, r.text
        body = r.json()
        c.headers["X-CSRF-Token"] = body["csrf_token"]
        c.user, c.tenant = body["user"], body["tenant"]
        return c

    return make
