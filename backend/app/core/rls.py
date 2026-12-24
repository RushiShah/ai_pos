"""Row-level security for tenant tables. Used by migrations."""


def rls_statements(table: str, column: str = "tenant_id", grants: str = "SELECT, INSERT, UPDATE, DELETE") -> list[str]:
    match = f"{column} = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON {table} USING ({match}) WITH CHECK ({match})",
        f"GRANT {grants} ON {table} TO pos_app",
    ]


def enable_rls(op, table: str, column: str = "tenant_id", grants: str = "SELECT, INSERT, UPDATE, DELETE") -> None:
    for sql in rls_statements(table, column, grants):
        op.execute(sql)
