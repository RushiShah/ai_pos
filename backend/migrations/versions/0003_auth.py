from alembic import op

from app.core.rls import enable_rls

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            email text NOT NULL,
            name text NOT NULL,
            status text NOT NULL CHECK (status IN ('invited', 'active', 'inactive')),
            UNIQUE (tenant_id, email),
            UNIQUE (tenant_id, id)
        )
    """)
    enable_rls(op, "users")
    op.execute("""
        CREATE TABLE identities (
            user_id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            email text NOT NULL UNIQUE CHECK (email = lower(email)),
            password_hash text
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            user_id uuid NOT NULL,
            tenant_id uuid NOT NULL,
            token_hash text NOT NULL UNIQUE,
            csrf_token text NOT NULL,
            ip text,
            user_agent text,
            last_seen_at timestamptz NOT NULL,
            revoked_at timestamptz
        )
    """)
    op.execute("CREATE INDEX ON sessions (user_id)")
    op.execute("""
        CREATE TABLE login_events (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            tenant_id uuid,
            user_id uuid,
            email text NOT NULL,
            success boolean NOT NULL,
            reason text,
            ip text,
            user_agent text
        )
    """)
    op.execute("CREATE INDEX ON login_events (tenant_id, id DESC)")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON identities, sessions TO pos_app")
    op.execute("GRANT SELECT, INSERT ON login_events TO pos_app")
