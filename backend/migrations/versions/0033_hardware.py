"""Devices attached to a register, and what was sent to them.

Revision ID: 0033
Revises: 0032
"""
from alembic import op

from app.core.rls import enable_rls

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "register_devices": "register_id uuid NOT NULL, kind text NOT NULL, name text NOT NULL, station_id uuid, "
                        "simulate text NOT NULL, status text NOT NULL, last_error text NOT NULL, "
                        "archived_at timestamptz",
    "device_jobs": "device_id uuid NOT NULL, content text NOT NULL, status text NOT NULL, "
                   "error text NOT NULL, attempts integer NOT NULL",
}


def upgrade() -> None:
    for table, columns in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants="SELECT, INSERT, UPDATE")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
