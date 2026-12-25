from alembic import op

from app.core.rls import enable_rls

revision = "0016"
down_revision = "0015"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute(f"""
        CREATE TABLE payments ({BASE},
            branch_id uuid NOT NULL, register_id uuid, received_by uuid NOT NULL, method text NOT NULL,
            amount numeric(19,4) NOT NULL CHECK (amount > 0), fee numeric(19,4) NOT NULL, reference text NOT NULL,
            sale_id uuid, document_id uuid, account_id uuid,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, sale_id) REFERENCES sales (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON payments (tenant_id, sale_id)")
    # sales made before this were all cash; the owner is exempt from row security only while it is not forced
    op.execute("ALTER TABLE sales NO FORCE ROW LEVEL SECURITY")
    op.execute("""
        INSERT INTO payments
        SELECT gen_random_uuid(), created_at, tenant_id, branch_id, register_id, cashier_id, 'cash',
               LEAST(tendered, total), 0, '', id, NULL, NULL
        FROM sales WHERE LEAST(tendered, total) > 0
    """)
    op.execute("ALTER TABLE sales FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE TABLE authorisations ({BASE},
            device_id uuid NOT NULL, method text NOT NULL, amount numeric(19,4) NOT NULL, status text NOT NULL,
            account_id uuid, sale_id uuid,
            PRIMARY KEY (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE gift_cards ({BASE}, code text NOT NULL,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, code))
    """)
    op.execute(f"""
        CREATE TABLE value_entries ({BASE},
            account_id uuid NOT NULL, amount numeric(19,4) NOT NULL, source_id uuid NOT NULL,
            PRIMARY KEY (tenant_id, id))
    """)
    op.execute("CREATE INDEX ON value_entries (tenant_id, account_id)")
    enable_rls(op, "payments", grants="SELECT, INSERT")
    op.execute("GRANT UPDATE (sale_id) ON payments TO pos_app")  # a deposit joins the sale it became
    enable_rls(op, "authorisations", grants="SELECT, INSERT, UPDATE")
    enable_rls(op, "gift_cards", grants="SELECT, INSERT")
    enable_rls(op, "value_entries", grants="SELECT, INSERT")
