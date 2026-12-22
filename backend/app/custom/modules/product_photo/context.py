from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PhotoContext:
    original: Path | None  # the photo as it was taken, once a processed copy replaced it
    hint: str | None
    bg_color: tuple[int, int, int]


# Set around one image job. asyncio.to_thread copies the context, so the provider reads it in
# the thread the core runs it in.
current_photo: ContextVar[PhotoContext | None] = ContextVar("current_photo", default=None)
