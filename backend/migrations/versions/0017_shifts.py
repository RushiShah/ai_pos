from alembic import op

from app.core.rls import enable_rls

revision = "0017"
down_revision = "0016"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute(f"""
        CREATE TABLE shifts ({BASE},
            branch_id uuid NOT NULL, register_id uuid NOT NULL,
            opened_by uuid NOT NULL, opened_at timestamptz NOT NULL,
            opening_float numeric(19,4) NOT NULL CHECK (opening_float >= 0),
            closed_by uuid, closed_at timestamptz, counted numeric(19,4), expected_at_close numeric(19,4),
            note text NOT NULL, approved_by uuid, approved_at timestamptz,
            PRIMARY KEY (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON shifts (tenant_id, register_id, opened_at)")
    op.execute(f"""
        CREATE TABLE cash_movements ({BASE},
            shift_id uuid NOT NULL, kind text NOT NULL, amount numeric(19,4) NOT NULL CHECK (amount >= 0),
            reason text NOT NULL, made_by uuid NOT NULL, made_at timestamptz NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, shift_id) REFERENCES shifts (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON cash_movements (tenant_id, shift_id)")
    op.execute("ALTER TABLE sales ADD COLUMN shift_id uuid")
    op.execute("ALTER TABLE payments ADD COLUMN shift_id uuid")
    op.execute("CREATE INDEX ON sales (tenant_id, shift_id)")
    op.execute("CREATE INDEX ON payments (tenant_id, shift_id)")
    enable_rls(op, "shifts", grants="SELECT, INSERT, UPDATE")
    enable_rls(op, "cash_movements", grants="SELECT, INSERT")
