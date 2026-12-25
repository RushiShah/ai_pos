"""Rooms and stays, consignment stock, and sign-in links for customers and suppliers.

Revision ID: 0032
Revises: 0031
"""
from alembic import op

from app.core.rls import enable_rls

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
EDITABLE = "SELECT, INSERT, UPDATE"
TABLES = {
    "room_types": ("name text NOT NULL, product_id uuid NOT NULL, sleeps integer NOT NULL, UNIQUE (tenant_id, name)",
                   EDITABLE),
    "rooms": ("branch_id uuid NOT NULL, room_type_id uuid NOT NULL, number text NOT NULL, "
              "housekeeping text NOT NULL, UNIQUE (tenant_id, branch_id, number)", EDITABLE),
    "stays": ("branch_id uuid NOT NULL, number text NOT NULL, room_type_id uuid NOT NULL, room_id uuid, "
              "customer_id uuid NOT NULL, arrives date NOT NULL, departs date NOT NULL, adults integer NOT NULL, "
              "rate numeric(19,4) NOT NULL, status text NOT NULL, document_id uuid", EDITABLE),
    "folio_charges": ("stay_id uuid NOT NULL, product_id uuid NOT NULL, name text NOT NULL, "
                      "quantity numeric(19,4) NOT NULL, unit_price numeric(19,4) NOT NULL, added_by uuid NOT NULL, "
                      "void_reason text NOT NULL", EDITABLE),
    "consignment_settlements": ("supplier_id uuid NOT NULL, through timestamptz NOT NULL, invoice_id uuid NOT NULL",
                                "SELECT, INSERT"),
    "portal_links": ("kind text NOT NULL, subject_id uuid NOT NULL, token_hash text NOT NULL, "
                     "branch_id uuid, created_by uuid NOT NULL, expires_at timestamptz NOT NULL, revoked_at timestamptz, "
                     "last_used_at timestamptz", EDITABLE),
}


def upgrade() -> None:
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("ALTER TABLE products ADD COLUMN consignment_supplier_id uuid")


def downgrade() -> None:
    op.execute("ALTER TABLE products DROP COLUMN consignment_supplier_id")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
