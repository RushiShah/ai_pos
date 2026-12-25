"""Government filings, message wording per language, emailed sign-in links.

Revision ID: 0034
Revises: 0033
"""
from alembic import op

from app.core.rls import enable_rls

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE government_filings (id uuid NOT NULL, created_at timestamptz NOT NULL, "
               "tenant_id uuid NOT NULL REFERENCES tenants(id), kind text NOT NULL, subject text NOT NULL, "
               "reference text NOT NULL, status text NOT NULL, request jsonb NOT NULL, response jsonb NOT NULL, "
               "PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, kind, subject))")
    enable_rls(op, "government_filings", grants="SELECT, INSERT")
    op.execute("ALTER TABLE customers ADD COLUMN language text NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE message_templates ADD COLUMN language text NOT NULL DEFAULT 'en'")
    op.execute("ALTER TABLE message_templates DROP CONSTRAINT message_templates_tenant_id_key_key")
    op.execute("ALTER TABLE message_templates ADD UNIQUE (tenant_id, key, language)")
    op.execute("ALTER TABLE auth_tokens DROP CONSTRAINT auth_tokens_kind_check")
    op.execute("ALTER TABLE auth_tokens ADD CONSTRAINT auth_tokens_kind_check "
               "CHECK (kind IN ('invite', 'reset', 'signin'))")


def downgrade() -> None:
    op.execute("DELETE FROM auth_tokens WHERE kind = 'signin'")
    op.execute("ALTER TABLE auth_tokens DROP CONSTRAINT auth_tokens_kind_check")
    op.execute("ALTER TABLE auth_tokens ADD CONSTRAINT auth_tokens_kind_check CHECK (kind IN ('invite', 'reset'))")
    op.execute("ALTER TABLE message_templates DROP COLUMN language")
    op.execute("ALTER TABLE message_templates ADD UNIQUE (tenant_id, key)")
    op.execute("ALTER TABLE customers DROP COLUMN language")
    op.execute("DROP TABLE government_filings")
