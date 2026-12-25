from alembic import op

from app.core.rls import enable_rls

revision = "0023"
down_revision = "0022"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "expense_categories": ("name text NOT NULL, account text NOT NULL, UNIQUE (tenant_id, name)", "SELECT, INSERT"),
    "money_accounts": ("name text NOT NULL, kind text NOT NULL, opening_balance numeric(19,4) NOT NULL", "SELECT, INSERT"),
    "expenses": ("branch_id uuid NOT NULL, category_id uuid NOT NULL, amount numeric(19,4) NOT NULL, "
                 "tax_amount numeric(19,4) NOT NULL, supplier text NOT NULL, note text NOT NULL, spent_on date NOT NULL, "
                 "account_id uuid, attachment_name text, attachment_type text, reverses uuid, made_by uuid NOT NULL, "
                 "UNIQUE (tenant_id, reverses)", "SELECT, INSERT"),
    "account_transfers": ("from_id uuid, to_id uuid, amount numeric(19,4) NOT NULL CHECK (amount > 0), "
                          "moved_on date NOT NULL, note text NOT NULL, made_by uuid NOT NULL", "SELECT, INSERT"),
    "settlements": ("method text NOT NULL, starts date NOT NULL, ends date NOT NULL, expected numeric(19,4) NOT NULL, "
                    "received numeric(19,4) NOT NULL, account_id uuid NOT NULL, settled_on date NOT NULL, "
                    "made_by uuid NOT NULL", "SELECT, INSERT"),
    "period_closes": ("through date NOT NULL, closed_by uuid NOT NULL", "SELECT, INSERT"),
    "report_views": ("user_id uuid NOT NULL, report text NOT NULL, name text NOT NULL, params jsonb NOT NULL, "
                     "shared boolean NOT NULL", "SELECT, INSERT, DELETE"),
    "report_schedules": ("user_id uuid NOT NULL, report text NOT NULL, name text NOT NULL, params jsonb NOT NULL, "
                         "frequency text NOT NULL, email text NOT NULL, next_on date NOT NULL",
                         "SELECT, INSERT, UPDATE, DELETE"),
}


def upgrade():
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("CREATE INDEX ON expenses (tenant_id, spent_on)")
    op.execute("ALTER TABLE supplier_payments ADD COLUMN account_id uuid")
    op.execute("CREATE INDEX ON sales (tenant_id, sold_at)")
    op.execute("CREATE INDEX ON sale_lines (tenant_id, sale_id)")


def downgrade():
    op.execute("ALTER TABLE supplier_payments DROP COLUMN account_id")
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
