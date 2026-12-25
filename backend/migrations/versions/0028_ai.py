from alembic import op

from app.core.rls import enable_rls

revision = "0028"
down_revision = "0027"

BASE = "id uuid NOT NULL, created_at timestamptz NOT NULL, tenant_id uuid NOT NULL REFERENCES tenants(id)"
TABLES = {
    "ai_requests": "user_id uuid NOT NULL, question text NOT NULL, tool text NOT NULL, provider text NOT NULL, "
                   "prompt_version text NOT NULL, tokens integer NOT NULL, latency_ms integer NOT NULL, "
                   "helpful boolean, comment text NOT NULL DEFAULT ''",
    "ai_actions": "kind text NOT NULL, payload jsonb NOT NULL, preview text NOT NULL, status text NOT NULL, "
                  "requested_by uuid NOT NULL, decided_by uuid, decided_at timestamptz, result text NOT NULL DEFAULT ''",
}


def upgrade():
    for table, columns in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({BASE}, {columns}, PRIMARY KEY (tenant_id, id))")
        enable_rls(op, table, grants="SELECT, INSERT, UPDATE")
    op.execute("CREATE INDEX ON ai_requests (tenant_id, created_at)")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TABLE {table}")
