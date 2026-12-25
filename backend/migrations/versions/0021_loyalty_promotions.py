from alembic import op

from app.core.rls import enable_rls

revision = "0021"
down_revision = "0020"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"


def upgrade():
    op.execute("""
        ALTER TABLE customers
            ADD COLUMN addresses jsonb NOT NULL DEFAULT '[]',
            ADD COLUMN birthday date,
            ADD COLUMN marketing_email boolean NOT NULL DEFAULT false,
            ADD COLUMN marketing_sms boolean NOT NULL DEFAULT false,
            ADD COLUMN credit_limit numeric(19,4) CHECK (credit_limit >= 0),
            ADD COLUMN referred_by uuid,
            ADD COLUMN merged_into uuid
    """)
    op.execute("CREATE INDEX ON sales (tenant_id, customer_id)")
    op.execute(f"""
        CREATE TABLE customer_notes ({BASE},
            customer_id uuid NOT NULL, kind text NOT NULL, text text NOT NULL, rating integer, author_id uuid NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE point_entries ({BASE},
            customer_id uuid NOT NULL, points numeric(19,4) NOT NULL, reason text NOT NULL, source_id uuid NOT NULL,
            sale_id uuid,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON point_entries (tenant_id, customer_id)")
    op.execute("CREATE INDEX ON point_entries (tenant_id, sale_id)")
    op.execute(f"""
        CREATE TABLE campaigns ({BASE},
            name text NOT NULL, channel text NOT NULL, message text NOT NULL, segment jsonb NOT NULL,
            recipients integer NOT NULL, sent_by uuid NOT NULL,
            PRIMARY KEY (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE promotions ({BASE},
            name text NOT NULL, code text, active boolean NOT NULL DEFAULT true, usage_limit integer,
            per_customer_limit integer, rules jsonb NOT NULL,
            PRIMARY KEY (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE promotion_uses ({BASE},
            promotion_id uuid NOT NULL, sale_id uuid NOT NULL, customer_id uuid, amount numeric(19,4) NOT NULL,
            PRIMARY KEY (tenant_id, id),
            FOREIGN KEY (tenant_id, sale_id) REFERENCES sales (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ON promotion_uses (tenant_id, promotion_id)")
    for table in ("customer_notes", "campaigns", "point_entries", "promotion_uses"):
        enable_rls(op, table, grants="SELECT, INSERT")
    enable_rls(op, "promotions", grants="SELECT, INSERT, UPDATE")


def downgrade():
    for table in ("promotion_uses", "promotions", "campaigns", "point_entries", "customer_notes"):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE customers DROP COLUMN addresses, DROP COLUMN birthday, DROP COLUMN marketing_email, "
               "DROP COLUMN marketing_sms, DROP COLUMN credit_limit, DROP COLUMN referred_by, "
               "DROP COLUMN merged_into")
