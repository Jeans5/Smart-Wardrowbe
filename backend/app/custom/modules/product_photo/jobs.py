"""Runs the redraw inside the core's own background-removal job.

The core queues, runs, cancels and stores image jobs; this only adds what a product photo
needs around them: start one after a new photo, hand the provider its context, and make sure
an automatic one that fails never leaves an item unusable.
"""

import logging
from datetime import datetime
from functools import wraps
from typing import Any

from app.custom import core
from app.custom.module import Job
from app.custom.modules.product_photo import settings
from app.custom.modules.product_photo.context import PhotoContext, current_photo

logger = logging.getLogger(__name__)

BG_COLOR = "#FFFFFF"
HINT_DESCRIPTION_MAX = 400


def _label(value: str | None) -> str | None:
    if not value or value == "unknown":
        return None
    return value.replace("_", " ").replace("-", " ")


def product_photo_hint(item: core.ClothingItem) -> str | None:
    """What tagging already saw of the item, to steer the redraw - above all its fabric.

    Only facts from the analysis or the person's own edits, so it can tell the model
    "this is cotton, these are shoes" without inventing anything the photo does not show.
    """
    kind = _label(item.subtype) or _label(item.type)
    if not kind:
        return None
    lines = [f"- Item: {kind}"]
    if material := _label(item.material):
        lines.append(f"- Material: {material}")
    if pattern := _label(item.pattern):
        lines.append(f"- Pattern: {pattern}")
    colours = [_label(c) for c in [item.primary_color, *(item.colors or [])]]
    colours = list(dict.fromkeys(c for c in colours if c))
    if colours:
        lines.append(f"- Colours: {', '.join(colours)}")
    if item.ai_description:
        description = " ".join(item.ai_description.split())
        if len(description) > HINT_DESCRIPTION_MAX:
            description = description[: HINT_DESCRIPTION_MAX - 1].rstrip() + "…"
        lines.append(f"- Description: {description}")
    return "\n".join(lines)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


async def _photo_context(ctx: dict, item_id: str, bg_color: str) -> PhotoContext:
    async with core.worker_db(ctx) as db:
        item = await core.load_item(db, item_id)
        original = item.original_image_path if item else None
        return PhotoContext(
            original=core.storage_file(original) if original else None,
            hint=product_photo_hint(item) if item else None,
            bg_color=_rgb(bg_color),
        )


async def queue_auto_photo(redis: Any, db: Any, item: core.ClothingItem) -> bool:
    """Queue the automatic product photo of an item with a new photo.

    original_image_path set means this photo was processed before; the person may have chosen
    it, and paying for a second redraw would surprise them.
    """
    if not settings.auto_enabled() or not item.image_path or item.original_image_path:
        return False
    if not core.item_is_at_rest(item):
        return False
    started_at = item.ai_started_at.isoformat() if item.ai_started_at else None
    queued = await core.queue_background_job(
        redis, db, item, BG_COLOR, auto=True, analysis_started_at=started_at
    )
    if queued:
        logger.info(f"Queued product photo for item {item.id}")
    return queued


async def _is_first_analysis(ctx: dict, item_id: str) -> bool:
    async with core.worker_db(ctx) as db:
        item = await core.load_item(db, item_id)
        return item is not None and not item.ai_processed


async def _queue_after_tagging(ctx: dict, item_id: str) -> None:
    redis = ctx.get("redis")
    if redis is None:
        logger.warning(f"No Redis in worker context; skipping product photo for item {item_id}")
        return
    async with core.worker_db(ctx) as db:
        item = await core.load_item(db, item_id)
        if item is not None:
            await queue_auto_photo(redis, db, item)


def wrap_tagging(core_job: Job) -> Job:
    """A photo that was analysed for the first time gets its product photo right after.

    After the tags are committed, so the redraw can be told what the item is, and outside the
    core job, so a problem here can never undo or retry the tagging itself.
    """

    @wraps(core_job)
    async def tag_item_image(ctx: dict, item_id: str, *args: Any, **kwargs: Any) -> Any:
        first = False
        if settings.auto_enabled():
            try:
                first = await _is_first_analysis(ctx, item_id)
            except Exception:
                logger.exception(f"Could not check item {item_id} for a product photo")
        result = await core_job(ctx, item_id, *args, **kwargs)
        if first and isinstance(result, dict) and result.get("status") == "success":
            try:
                await _queue_after_tagging(ctx, item_id)
            except Exception:
                logger.exception(f"Could not queue a product photo for item {item_id}")
        return result

    return tag_item_image


def wrap_background_removal(core_job: Job) -> Job:
    @wraps(core_job)
    async def remove_item_background_job(
        ctx: dict,
        item_id: str,
        bg_color_hex: str,
        *args: Any,
        auto: bool = False,
        analysis_started_at: str | None = None,
        **kwargs: Any,
    ) -> Any:
        token = current_photo.set(await _photo_context(ctx, item_id, bg_color_hex))
        try:
            result = await core_job(ctx, item_id, bg_color_hex, *args, **kwargs)
        finally:
            current_photo.reset(token)

        started_at = _parse_time(analysis_started_at)
        failed = isinstance(result, dict) and result.get("status") == "error"
        if auto and (failed or started_at):
            async with core.worker_db(ctx) as db:
                if failed:
                    logger.warning(f"Automatic product photo failed for item {item_id}")
                    await core.keep_own_photo(db, item_id)
                if started_at:
                    await core.restore_analysis_start(db, item_id, started_at)
        return result

    return remove_item_background_job


async def on_photo_replaced(db: Any, item: core.ClothingItem) -> None:
    """A replaced photo is a new photo too, so it gets the same automatic product photo."""
    if not settings.auto_enabled():
        return
    async with core.redis_pool() as redis:
        await queue_auto_photo(redis, db, item)
    await core.refresh_item(db, item)
