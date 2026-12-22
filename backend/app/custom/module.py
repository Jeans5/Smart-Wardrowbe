from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import APIRouter

Job = Callable[..., Awaitable[Any]]


@dataclass(frozen=True)
class CustomModule:
    """Everything one feature adds. All parts are optional; plugs.py wires them up."""

    name: str
    # Whether the feature is switched on. While it is off nothing below changes the core, so
    # the core then behaves, and passes its own tests, exactly as it does upstream.
    active: Callable[[], bool] = lambda: True
    # Served under /api/v1/custom/<name>.
    router: APIRouter | None = None
    # Extra background tasks. worker_* run next to the AI tagging, image_functions on the
    # separate image queue.
    worker_functions: tuple[Job, ...] = ()
    worker_cron_jobs: tuple[Any, ...] = ()
    image_functions: tuple[Job, ...] = ()
    # Core job name -> function that takes the core job and returns one that does more.
    wraps: Mapping[str, Callable[[Job], Job]] = field(default_factory=dict)
    # Value of BG_REMOVAL_PROVIDER -> function that builds the provider.
    background_providers: Mapping[str, Callable[[], Any]] = field(default_factory=dict)
    # Extra keys for /health/features, which the frontend reads.
    features: Callable[[], dict[str, Any]] | None = None
    # The photo AI tagging should look at, given the item; None leaves the core's choice.
    analysis_photo: Callable[[Any], Path | None] | None = None
    # Query conditions for the items in the progress banner's current run, given the user id.
    analysis_run_scope: Callable[[Any], tuple[Any, ...]] | None = None
    # Awaited with (db, item) after a photo was replaced and committed.
    on_photo_replaced: Callable[[Any, Any], Awaitable[None]] | None = None
