from alembic import context
from sqlalchemy import create_engine

from app.core.config import load

engine = create_engine(load().owner_database_url)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
