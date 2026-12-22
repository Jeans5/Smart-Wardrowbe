"""Alembic environment for the custom layer's own tables. Mirrors the core's env.py."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.custom import core
from app.custom.database import VERSION_TABLE, CustomBase
from app.custom.modules import MODULES  # noqa: F401 - registers every module's tables

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=CustomBase.metadata,
        version_table=VERSION_TABLE,
        # Autogenerate sees the whole database; the core's tables are not ours to drop.
        include_name=lambda name, type_, _parents: (
            type_ != "table" or (name or "").startswith("custom_")
        ),
    )
    with context.begin_transaction():
        context.execute("SET LOCAL lock_timeout = '10s'")
        context.run_migrations()


async def main() -> None:
    engine = create_async_engine(core.database_url(), poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()


asyncio.run(main())
