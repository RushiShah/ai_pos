from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("""
        CREATE TABLE auth_tokens (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            user_id uuid NOT NULL,
            tenant_id uuid NOT NULL,
            kind text NOT NULL CHECK (kind IN ('invite', 'reset')),
            token_hash text NOT NULL UNIQUE,
            expires_at timestamptz NOT NULL,
            used_at timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE mock_messages (
            id uuid PRIMARY KEY,
            created_at timestamptz NOT NULL,
            channel text NOT NULL,
            recipient text NOT NULL,
            subject text,
            body text NOT NULL
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON auth_tokens TO pos_app")
    op.execute("GRANT SELECT, INSERT ON mock_messages TO pos_app")
