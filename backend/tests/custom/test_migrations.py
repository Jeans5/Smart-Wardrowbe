"""Our own tables live beside the core's, with their own history."""

import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from app.custom.database import VERSION_TABLE, CustomBase
from app.database import Base

BACKEND = Path(__file__).resolve().parents[2]
DATABASE = "wardrobe_custom_migration_test"
REVISION = """
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    op.create_table(
        "custom_example_wish",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("item_id", sa.UUID, sa.ForeignKey("clothing_items.id", ondelete="CASCADE")),
    )
"""


def _alembic(url: str, *args: str) -> str:
    done = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": url},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.asyncio
async def test_custom_tables_leave_the_core_history_alone(tmp_path):
    base = make_url(os.environ["TEST_DATABASE_URL"])
    admin = base.set(drivername="postgresql", database="postgres").render_as_string(False)
    url = base.set(database=DATABASE).render_as_string(False)
    connection = await asyncpg.connect(admin)
    try:
        await connection.execute(f"DROP DATABASE IF EXISTS {DATABASE}")
        await connection.execute(f"CREATE DATABASE {DATABASE}")

        _alembic(url, "upgrade", "head")
        core_head = _alembic(url, "current")
        _alembic(url, "-c", "custom_alembic.ini", "upgrade", "head")

        # A module's first table, from a versions folder that only exists in this test.
        (tmp_path / "0001_wish.py").write_text(REVISION)
        config = tmp_path / "alembic.ini"
        config.write_text(
            (BACKEND / "custom_alembic.ini")
            .read_text()
            .replace(
                "script_location = app/custom/migrations",
                f"script_location = {BACKEND}/app/custom/migrations\n"
                f"version_locations = {tmp_path}",
            )
        )
        _alembic(url, "-c", str(config), "upgrade", "head")

        # The core still knows exactly where it was and has nothing to do.
        assert _alembic(url, "current") == core_head
        _alembic(url, "upgrade", "head")
        check = await asyncpg.connect(url.replace("+asyncpg", ""))
        try:
            assert await check.fetchval(f"SELECT version_num FROM {VERSION_TABLE}") == "0001"
            assert await check.fetchval("SELECT count(*) FROM custom_example_wish") == 0
        finally:
            await check.close()
    finally:
        await connection.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        await connection.close()


def test_our_tables_are_named_as_ours_and_kept_out_of_the_core():
    assert all(name.startswith("custom_") for name in CustomBase.metadata.tables)
    assert not any(name.startswith("custom_") for name in Base.metadata.tables)
