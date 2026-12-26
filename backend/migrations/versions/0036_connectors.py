"""Connections to delivery apps, online stores, couriers, accounting and payroll services.

Revision ID: 0036
Revises: 0035
"""
from alembic import op

from app.core.rls import enable_rls

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "connections": "kind text NOT NULL, name text NOT NULL, channel_id uuid, config jsonb NOT NULL, "
                   "behaves text NOT NULL, last_error text NOT NULL",
    "connection_runs": "connection_id uuid NOT NULL, action text NOT NULL, status text NOT NULL, "
                       "summary text NOT NULL, error text NOT NULL, params jsonb NOT NULL, detail jsonb NOT NULL, "
                       "retried boolean NOT NULL",
}


def upgrade() -> None:
    for table, columns in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants="SELECT, INSERT, UPDATE")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
