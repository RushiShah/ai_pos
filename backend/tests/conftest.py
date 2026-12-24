import os
import tempfile
from pathlib import Path

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "postgresql+psycopg://pos_app:pos_app_dev@127.0.0.1:5439/pos_test"
os.environ["OWNER_DATABASE_URL"] = "postgresql+psycopg://pos_owner:pos_owner_dev@127.0.0.1:5439/pos_test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6380/1"
os.environ["FILES_DIR"] = tempfile.mkdtemp(prefix="pos-files-")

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


@pytest.fixture
def member(app):
    """Create a signed-in user in an owner's tenant with the given template roles."""
    from app.access import service as access
    from app.auth import passwords
    from app.auth.models import Identity
    from app.core.db import session_scope
    from app.users.models import User

    def make(owner, email, role="Cashier", scope_type="tenant", scope_id=None, expires_at=None):
        tenant_id = owner.tenant["id"]
        with session_scope(tenant_id) as db:
            user = User(tenant_id=tenant_id, email=email, name=email.split("@")[0])
            db.add(user)
            db.flush()
            db.add(Identity(user_id=user.id, tenant_id=tenant_id, email=email,
                            password_hash=passwords.hash_password(PASSWORD)))
            access.assign(db, tenant_id, user.id, access.role_by_name(db, role).id,
                          scope_type, scope_id, expires_at)
        c = TestClient(app)
        r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
        c.user, c.tenant = r.json()["user"], r.json()["tenant"]
        return c

    return make


@pytest.fixture
def org(owner_engine):
    """Add a second branch with a register and warehouse in each branch."""
    from app.core.db import session_scope
    from app.org.models import Branch, Register, Warehouse
    from sqlalchemy import select

    def make(owner):
        with session_scope(owner.tenant["id"]) as db:
            b1 = db.scalars(select(Branch)).one()
            b2 = Branch(tenant_id=b1.tenant_id, legal_entity_id=b1.legal_entity_id, name="Second", code="B2",
                        timezone=b1.timezone)
            db.add(b2)
            db.flush()
            out = {"b1": str(b1.id), "b2": str(b2.id), "legal_entity": str(b1.legal_entity_id)}
            for key, branch in (("1", b1), ("2", b2)):
                r = Register(tenant_id=b1.tenant_id, branch_id=branch.id, name=f"Till {key}", code=f"T{key}")
                w = Warehouse(tenant_id=b1.tenant_id, branch_id=branch.id, name=f"Store {key}")
                db.add_all([r, w])
                db.flush()
                out |= {f"r{key}": str(r.id), f"w{key}": str(w.id)}
        return out

    return make
