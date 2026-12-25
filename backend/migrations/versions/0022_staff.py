from alembic import op

from app.core.rls import enable_rls

revision = "0022"
down_revision = "0021"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "employees": ("""user_id uuid NOT NULL, job_title text NOT NULL, status text NOT NULL, pay_reference text NOT NULL,
                     hourly_rate numeric(19,4), hired_on date, UNIQUE (tenant_id, user_id)""", "SELECT, INSERT, UPDATE"),
    "attendance_events": ("user_id uuid NOT NULL, branch_id uuid NOT NULL, kind text NOT NULL, "
                          "at timestamptz NOT NULL, source text NOT NULL", "SELECT, INSERT"),
    "attendance_corrections": ("user_id uuid NOT NULL, branch_id uuid NOT NULL, day date NOT NULL, "
                               "worked_minutes integer NOT NULL, reason text NOT NULL, corrected_by uuid NOT NULL",
                               "SELECT, INSERT"),
    "rota_entries": ("user_id uuid NOT NULL, branch_id uuid NOT NULL, day date NOT NULL, starts text NOT NULL, "
                     "ends text NOT NULL, note text NOT NULL", "SELECT, INSERT, DELETE"),
    "commission_rules": ("name text NOT NULL, percent numeric(7,4) NOT NULL, product_id uuid, category_id uuid, "
                         "user_id uuid, active boolean NOT NULL DEFAULT true", "SELECT, INSERT, UPDATE"),
    "commission_entries": ("user_id uuid NOT NULL, sale_id uuid NOT NULL, amount numeric(19,4) NOT NULL, "
                           "base numeric(19,4) NOT NULL, reason text NOT NULL, source_id uuid NOT NULL, "
                           "at timestamptz NOT NULL", "SELECT, INSERT"),
    "tips": ("user_id uuid NOT NULL, branch_id uuid NOT NULL, sale_id uuid, amount numeric(19,4) NOT NULL "
             "CHECK (amount > 0), method text NOT NULL, recorded_by uuid NOT NULL, at timestamptz NOT NULL",
             "SELECT, INSERT"),
}


def upgrade():
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("CREATE INDEX ON attendance_events (tenant_id, at)")
    op.execute("CREATE INDEX ON commission_entries (tenant_id, at)")
    op.execute("CREATE INDEX ON commission_entries (tenant_id, sale_id)")
    op.execute("CREATE INDEX ON tips (tenant_id, at)")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
