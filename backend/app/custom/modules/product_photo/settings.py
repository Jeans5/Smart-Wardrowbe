from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.custom import core

PROVIDER_NAME = "gemini"


class ProductPhotoSettings(BaseSettings):
    """Read from the same environment as the core settings.

    BG_REMOVAL_PROVIDER=gemini switches product photos on. Image output is a paid Gemini
    feature, so it needs a key from a project with billing enabled.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    # Google has shipped this model under several ids (preview, GA, older 2.5); the provider
    # falls back through the known ones when the configured id answers 404.
    product_photo_model: str = Field(default="gemini-3.1-flash-image-preview")
    product_photo_api_key: str | None = Field(default=None)  # falls back to AI_API_KEY
    product_photo_base_url: str = Field(default="https://generativelanguage.googleapis.com/v1beta")
    product_photo_image_size: str = Field(default="1K")
    product_photo_aspect_ratio: str = Field(default="1:1")
    # Run automatically for every new photo (new item, or a replaced photo).
    product_photo_auto: bool = Field(default=True)
    # Per request; all attempts together are also capped below the image job timeout.
    product_photo_timeout: int = Field(default=90, ge=10)

    @field_validator("product_photo_base_url")
    @classmethod
    def strip_base_url(cls, v: str) -> str:
        return v.strip().rstrip("/")


@lru_cache
def get_product_photo_settings() -> ProductPhotoSettings:
    return ProductPhotoSettings()


def enabled() -> bool:
    return core.background_removal_provider() == PROVIDER_NAME


def auto_enabled() -> bool:
    return enabled() and get_product_photo_settings().product_photo_auto


def api_key() -> str:
    return get_product_photo_settings().product_photo_api_key or core.gemini_api_key() or ""
