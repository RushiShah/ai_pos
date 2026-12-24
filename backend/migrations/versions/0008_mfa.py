from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.execute("""ALTER TABLE identities ADD COLUMN mfa_secret text,
        ADD COLUMN mfa_enabled boolean NOT NULL DEFAULT false, ADD COLUMN mfa_last_step bigint""")
