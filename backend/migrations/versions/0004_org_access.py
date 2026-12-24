from alembic import op

from app.core.rls import enable_rls

revision = "0004"
down_revision = "0003"

COMMON = """id uuid PRIMARY KEY, created_at timestamptz NOT NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id), UNIQUE (tenant_id, id)"""


def upgrade():
    # composite foreign keys stop a row pointing at another tenant's parent
    tables = {
        "legal_entities": """name text NOT NULL, trading_name text, contact jsonb NOT NULL DEFAULT '{}',
            tax_registrations jsonb NOT NULL DEFAULT '[]', archived_at timestamptz""",
        "branches": """legal_entity_id uuid NOT NULL, name text NOT NULL, code text NOT NULL,
            address jsonb NOT NULL DEFAULT '{}', timezone text NOT NULL, business_hours jsonb NOT NULL DEFAULT '{}',
            holidays jsonb NOT NULL DEFAULT '[]', archived_at timestamptz, UNIQUE (tenant_id, code),
            FOREIGN KEY (tenant_id, legal_entity_id) REFERENCES legal_entities (tenant_id, id)""",
        "warehouses": """branch_id uuid NOT NULL, name text NOT NULL, archived_at timestamptz,
            FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id)""",
        "registers": """branch_id uuid NOT NULL, name text NOT NULL, code text NOT NULL, archived_at timestamptz,
            UNIQUE (tenant_id, branch_id, code),
            FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id)""",
        "devices": """register_id uuid NOT NULL, name text NOT NULL, device_code text NOT NULL,
            revoked_at timestamptz, archived_at timestamptz, UNIQUE (tenant_id, device_code),
            FOREIGN KEY (tenant_id, register_id) REFERENCES registers (tenant_id, id)""",
        "roles": """name text NOT NULL, permissions text[] NOT NULL DEFAULT '{}',
            is_template boolean NOT NULL DEFAULT false, UNIQUE (tenant_id, name)""",
        "role_assignments": """user_id uuid NOT NULL, role_id uuid NOT NULL, scope_type text NOT NULL
            CHECK (scope_type IN ('tenant', 'legal_entity', 'branch', 'warehouse', 'register')),
            scope_id uuid, expires_at timestamptz,
            CHECK ((scope_type = 'tenant') = (scope_id IS NULL)),
            FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id),
            FOREIGN KEY (tenant_id, role_id) REFERENCES roles (tenant_id, id)""",
    }
    for name, columns in tables.items():
        op.execute(f"CREATE TABLE {name} ({COMMON}, {columns})")
        enable_rls(op, name)
    op.execute("CREATE INDEX ON role_assignments (tenant_id, user_id)")
