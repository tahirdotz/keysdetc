"""Alembic environment. URL comes from the config option or KEYSDETC_DATABASE_URL."""
import os

from alembic import context
from sqlalchemy import create_engine

from keysdetc.server.models import Base

config = context.config
target_metadata = Base.metadata
url = config.get_main_option("sqlalchemy.url") or os.environ.get("KEYSDETC_DATABASE_URL")
if not url:
    raise SystemExit("Set KEYSDETC_DATABASE_URL")

if context.is_offline_mode():
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=url.startswith("sqlite"))
        with context.begin_transaction():
            context.run_migrations()
