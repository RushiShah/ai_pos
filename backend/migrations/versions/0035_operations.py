"""Support tickets, operator settings, and repeat protection and use figures for the public API.

Revision ID: 0035
Revises: 0034
"""
from alembic import op

from app.core.rls import enable_rls

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "support_tickets": "subject text NOT NULL, status text NOT NULL, opened_by uuid NOT NULL, messages jsonb NOT NULL",
    "api_idempotency": "key_id uuid NOT NULL, idempotency_key text NOT NULL, request_hash text NOT NULL, "
                       "response jsonb NOT NULL, UNIQUE (tenant_id, key_id, idempotency_key)",
    "api_usage": "key_id uuid NOT NULL, day date NOT NULL, calls integer NOT NULL, UNIQUE (tenant_id, key_id, day)",
}


def upgrade() -> None:
    for table, columns in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants="SELECT, INSERT, UPDATE")
    # the operator may read tickets across businesses; answering is done inside the one business
    op.execute("""CREATE POLICY operator_list ON support_tickets FOR SELECT USING (
        NULLIF(current_setting('app.tenant_id', true), '') IS NULL AND current_setting('app.operator', true) = 'on')""")
    op.execute("CREATE TABLE platform_settings (key text PRIMARY KEY, value text NOT NULL)")
    op.execute("GRANT SELECT, INSERT, UPDATE ON platform_settings TO pos_app")


def downgrade() -> None:
    op.execute("DROP TABLE platform_settings")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
