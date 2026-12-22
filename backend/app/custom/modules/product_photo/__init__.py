"""Every new photo becomes a pressed product photo on white, drawn by a Gemini image model."""

from pathlib import Path
from typing import Any

from app.custom import core
from app.custom.module import CustomModule
from app.custom.modules.product_photo import jobs, settings
from app.custom.modules.product_photo.provider import (
    MIN_ATTEMPT_SECONDS,
    GeminiProductPhotoProvider,
)


def build_provider() -> GeminiProductPhotoProvider:
    config = settings.get_product_photo_settings()
    return GeminiProductPhotoProvider(
        api_key=settings.api_key(),
        model=config.product_photo_model,
        base_url=config.product_photo_base_url,
        image_size=config.product_photo_image_size,
        aspect_ratio=config.product_photo_aspect_ratio,
        request_timeout=config.product_photo_timeout,
        # Leaves the worker time to write the images and its status before the job timeout,
        # whose kill would strand the item in `processing`.
        total_budget=max(MIN_ATTEMPT_SECONDS * 2, core.image_job_timeout() - 30),
    )


def features() -> dict[str, Any]:
    active = settings.enabled() and bool(settings.api_key())
    return {
        "product_photo": active,
        "product_photo_auto": active and settings.auto_enabled(),
    }


def analysis_photo(item: core.ClothingItem) -> Path | None:
    """The photo that was taken: analysing a redraw would tag the model's rendition."""
    if not item.original_image_path:
        return None
    taken = core.storage_file(item.original_image_path)
    return taken if taken.exists() else None


def analysis_run_scope(user_id: Any) -> tuple[Any, ...]:
    """Counts an item from the moment it was analysed, also while its photo is being made.

    The core leaves out items an image job is working on. With a product photo behind every
    upload that would drop each item the moment its analysis is done, and the run's total
    would shrink and grow again.
    """
    return core.active_items_of(user_id)


MODULE = CustomModule(
    name="product-photo",
    active=settings.enabled,
    wraps={
        "tag_item_image": jobs.wrap_tagging,
        "remove_item_background_job": jobs.wrap_background_removal,
    },
    background_providers={settings.PROVIDER_NAME: build_provider},
    features=features,
    analysis_photo=analysis_photo,
    analysis_run_scope=analysis_run_scope,
    on_photo_replaced=jobs.on_photo_replaced,
)
