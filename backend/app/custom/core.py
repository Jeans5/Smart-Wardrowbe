"""The adapter: the only file in custom/ that touches core code.

When an upstream update renames or reshapes something, this is the file to fix; the modules
keep calling the same functions. tests/custom/test_plugs.py enforces that nothing else in
custom/ imports from the core.
"""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from arq import create_pool
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.item import ClothingItem, ItemStatus, ProcessingKind
from app.services.background_removal import BackgroundRemovalProvider
from app.services.item_service import ItemService
from app.workers.db import get_db_session
from app.workers.queues import IMAGE_QUEUE
from app.workers.settings import get_redis_settings

__all__ = [
    "BackgroundRemovalProvider",
    "ClothingItem",
    "active_items_of",
    "background_removal_provider",
    "database_url",
    "gemini_api_key",
    "image_job_timeout",
    "item_is_at_rest",
    "keep_own_photo",
    "load_item",
    "queue_background_job",
    "redis_pool",
    "refresh_item",
    "restore_analysis_start",
    "storage_file",
    "worker_db",
]

logger = logging.getLogger(__name__)


# --- Settings -----------------------------------------------------------------------------------
def database_url() -> str:
    return str(get_settings().database_url)


def background_removal_provider() -> str:
    return get_settings().bg_removal_provider


def gemini_api_key() -> str | None:
    return get_settings().ai_api_key


def image_job_timeout() -> int:
    return get_settings().image_job_timeout


def storage_file(relative_path: str) -> Path:
    return Path(get_settings().storage_path) / relative_path


# --- Database and queue -------------------------------------------------------------------------
@asynccontextmanager
async def worker_db(ctx: dict) -> AsyncGenerator[AsyncSession, None]:
    db = get_db_session(ctx)
    try:
        yield db
    finally:
        await db.close()


@asynccontextmanager
async def redis_pool() -> AsyncGenerator[Any, None]:
    redis = await create_pool(get_redis_settings())
    try:
        yield redis
    finally:
        await redis.aclose()


# --- Items --------------------------------------------------------------------------------------
async def load_item(db: AsyncSession, item_id: str) -> ClothingItem | None:
    result = await db.execute(select(ClothingItem).where(ClothingItem.id == UUID(item_id)))
    return result.scalar_one_or_none()


async def refresh_item(db: AsyncSession, item: ClothingItem) -> None:
    # Named columns only: a bare refresh would also expire relationships the caller has
    # already loaded and is about to serialize.
    await db.refresh(
        item,
        attribute_names=["status", "processing_kind", "ai_started_at", "ai_job_id", "updated_at"],
    )


def active_items_of(user_id: UUID) -> tuple[Any, ...]:
    return (ClothingItem.user_id == user_id, ClothingItem.is_archived.is_(False))


def item_is_at_rest(item: ClothingItem) -> bool:
    return item.status == ItemStatus.ready and item.processing_kind is None


async def queue_background_job(
    redis: Any, db: AsyncSession, item: ClothingItem, bg_color: str, **job_kwargs: Any
) -> bool:
    """Queue the core's background-removal job for one item, the way its own endpoint does.

    Returns whether a job was queued. An item that cannot be claimed is left alone, and one
    whose job could not be queued goes back to what it was.
    """
    item_service = ItemService(db)
    claim = await item_service.claim_for_image_job(
        item.id, item.user_id, ProcessingKind.background_removal
    )
    if claim is None:
        # Ends the transaction. Not a rollback, which would expire the caller's item.
        await db.commit()
        return False
    await db.commit()
    try:
        job = await redis.enqueue_job(
            "remove_item_background_job",
            str(item.id),
            bg_color,
            _job_id=claim.job_id,
            _queue_name=IMAGE_QUEUE,
            final_status=claim.final_status.value,
            **job_kwargs,
        )
        if job is None:
            raise RuntimeError("enqueue_job returned None")
    except Exception as e:
        logger.error(f"Failed to queue a background job for item {item.id}: {e}")
        await item_service.release_image_job_claim(item.id, claim)
        await db.commit()
        return False
    return True


async def keep_own_photo(db: AsyncSession, item_id: str) -> None:
    """Undo the error state of a failed background job: the item keeps the photo it had."""
    await db.execute(
        update(ClothingItem)
        .where(
            ClothingItem.id == UUID(item_id),
            ClothingItem.status == ItemStatus.error,
            ClothingItem.processing_kind == ProcessingKind.background_removal,
            ClothingItem.ai_job_id.is_(None),
        )
        .values(status=ItemStatus.ready, processing_kind=None)
    )
    await db.commit()


async def restore_analysis_start(db: AsyncSession, item_id: str, started_at: datetime) -> None:
    """Put back when the analysis started, which every image job clears.

    The progress banner derives its time estimate from it, and with a photo job behind every
    upload there would be no estimate left at all.
    """
    await db.execute(
        update(ClothingItem)
        .where(
            ClothingItem.id == UUID(item_id),
            ClothingItem.status == ItemStatus.ready,
            ClothingItem.ai_started_at.is_(None),
            ClothingItem.ai_completed_at.is_not(None),
        )
        .values(ai_started_at=started_at)
    )
    await db.commit()
