"""
Alembic environment.

Sources the database URL from the application's own Settings (single
source of truth — the same DATABASE_URL used by the running app), and
imports every ORM model module so `Base.metadata` is fully populated
before autogenerate compares it against the live schema.

Alembic itself runs synchronously, so the asyncpg-scheme URL
(postgresql+asyncpg://...) required by the application's async engine is
converted to the sync psycopg2 driver (postgresql+psycopg2://...) here,
purely for migration purposes.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# --- Make `src` importable when Alembic is invoked from the project root ---
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config.settings import get_settings  # noqa: E402

# Importing src.infrastructure.database.models (not just base.Base) is what
# actually populates Base.metadata: that package's __init__.py imports every
# individual model module, registering each mapped class's table.
from src.infrastructure.database import models  # noqa: E402, F401
from src.infrastructure.database.base import Base  # noqa: E402

# Alembic Config object, providing access to values within alembic.ini.
config = context.config

# Interpret the config file for Python logging, unless explicitly disabled.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata object used by 'autogenerate' to compare the live DB schema
# against the ORM model definitions.
target_metadata = Base.metadata


def _get_sync_database_url() -> str:
    """Return the app's DATABASE_URL with the driver swapped from asyncpg
    (used by the running application) to psycopg2 (used by Alembic, which
    runs synchronously)."""
    async_url = str(get_settings().database.url)
    return async_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode: emits SQL to be run manually,
    without a live DB connection."""
    url = _get_sync_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode: connects to the database directly
    and applies migrations through a live connection."""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _get_sync_database_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
