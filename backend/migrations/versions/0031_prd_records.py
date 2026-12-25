"""Buyer's state and reverse charge, commission targets, product attachments, erasing one customer.

Revision ID: 0031
Revises: 0030
"""
from alembic import op

from app.core.rls import enable_rls

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE customers ADD COLUMN region text NOT NULL DEFAULT '', "
               "ADD COLUMN reverse_charge boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE commission_rules ADD COLUMN monthly_target numeric(19,4)")
    op.execute("CREATE TABLE product_attachments (id uuid NOT NULL, created_at timestamptz NOT NULL, "
               "tenant_id uuid NOT NULL REFERENCES tenants(id), product_id uuid NOT NULL, name text NOT NULL, "
               "content_type text NOT NULL, size integer NOT NULL, PRIMARY KEY (tenant_id, id))")
    enable_rls(op, "product_attachments", grants="SELECT, INSERT, DELETE")
    op.execute("GRANT DELETE ON customer_notes TO pos_app")  # only for erasing one person's data


def downgrade() -> None:
    op.execute("REVOKE DELETE ON customer_notes FROM pos_app")
    op.execute("DROP TABLE product_attachments")
    op.execute("ALTER TABLE commission_rules DROP COLUMN monthly_target")
    op.execute("ALTER TABLE customers DROP COLUMN region, DROP COLUMN reverse_charge")
