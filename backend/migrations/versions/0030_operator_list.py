"""The operator console may read the list of businesses, to search and page it. Nothing inside them.

Revision ID: 0030
Revises: 0029
"""
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE POLICY operator_list ON tenants FOR SELECT USING (
        NULLIF(current_setting('app.tenant_id', true), '') IS NULL AND current_setting('app.operator', true) = 'on')""")


def downgrade() -> None:
    op.execute("DROP POLICY operator_list ON tenants")
