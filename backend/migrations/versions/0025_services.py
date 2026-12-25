from alembic import op

from app.core.rls import enable_rls

revision = "0025"
down_revision = "0024"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
ALL = "SELECT, INSERT, UPDATE"
TABLES = {
    "service_profiles": ("product_id uuid NOT NULL, duration_minutes integer NOT NULL, staff_ids uuid[] NOT NULL, "
                         "deposit numeric(19,4) NOT NULL, UNIQUE (tenant_id, product_id)", ALL),
    "salon_resources": ("branch_id uuid NOT NULL, name text NOT NULL", ALL),
    "appointments": ("branch_id uuid NOT NULL, customer_id uuid NOT NULL, product_id uuid NOT NULL, "
                     "staff_id uuid NOT NULL, resource_id uuid, starts_at timestamptz NOT NULL, "
                     "ends_at timestamptz NOT NULL, status text NOT NULL, series_id uuid, document_id uuid, "
                     "package_id uuid, notes text NOT NULL, reminded_at timestamptz", ALL),
    "package_plans": ("product_id uuid NOT NULL, service_id uuid NOT NULL, sessions integer NOT NULL, "
                      "valid_days integer NOT NULL, UNIQUE (tenant_id, product_id)", ALL),
    "membership_plans": ("name text NOT NULL, product_id uuid NOT NULL, period_days integer NOT NULL, "
                         "grace_days integer NOT NULL", ALL),
    "memberships": ("customer_id uuid NOT NULL, plan_id uuid NOT NULL, branch_id uuid NOT NULL, code text NOT NULL, "
                    "cancelled_reason text, auto_renew boolean NOT NULL, reminded_for date, "
                    "UNIQUE (tenant_id, code)", ALL),
    "membership_periods": ("membership_id uuid NOT NULL, starts date NOT NULL, ends date NOT NULL, "
                           "document_id uuid NOT NULL", ALL),
    "checkins": ("membership_id uuid NOT NULL, branch_id uuid NOT NULL, allowed boolean NOT NULL, "
                 "reason text NOT NULL", "SELECT, INSERT"),
    "class_sessions": ("branch_id uuid NOT NULL, name text NOT NULL, starts_at timestamptz NOT NULL, "
                       "minutes integer NOT NULL, capacity integer NOT NULL, trainer_id uuid", ALL),
    "class_bookings": ("session_id uuid NOT NULL, membership_id uuid NOT NULL, status text NOT NULL", ALL),
    "repair_jobs": ("number text NOT NULL, branch_id uuid NOT NULL, customer_id uuid NOT NULL, device text NOT NULL, "
                    "serial text NOT NULL, problem text NOT NULL, diagnosis text NOT NULL, status text NOT NULL, "
                    "technician_id uuid, lines jsonb NOT NULL, warranty_days integer NOT NULL, warranty_until date, "
                    "under_warranty boolean NOT NULL, document_id uuid", ALL),
    "repair_events": ("job_id uuid NOT NULL, status text NOT NULL, note text NOT NULL, user_id uuid NOT NULL",
                      "SELECT, INSERT"),
}


def upgrade():
    for table, (columns, grants) in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants=grants)
    op.execute("CREATE INDEX ON appointments (tenant_id, starts_at)")
    op.execute("CREATE INDEX ON membership_periods (tenant_id, membership_id)")
    op.execute("CREATE INDEX ON checkins (tenant_id, membership_id)")
    op.execute("CREATE INDEX ON repair_jobs (tenant_id, serial)")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
