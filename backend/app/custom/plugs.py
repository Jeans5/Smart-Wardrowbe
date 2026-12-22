"""The sockets the core calls into. Core files import from here and nowhere else in custom/.

A mistake in a module must not take the wardrobe down with it, so the plugs that run while a
person is waiting catch and log what a module raises. tests/custom/test_plugs.py fails when an
upstream update drops or renames one of the places these are called from.
"""

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from app.custom.module import CustomModule, Job
from app.custom.modules import MODULES

logger = logging.getLogger(__name__)


def _active() -> list[CustomModule]:
    return [module for module in MODULES if module.active()]


def extend_api(api_router: APIRouter) -> None:
    for module in MODULES:
        if module.router is not None:
            api_router.include_router(
                module.router, prefix=f"/custom/{module.name}", tags=[f"custom:{module.name}"]
            )


def job_name(job: Any) -> str:
    """The name arq registers a job under, for a plain coroutine or an arq Function."""
    return getattr(job, "name", None) or job.__qualname__


def _wrapped(jobs: list[Any]) -> list[Any]:
    result = []
    for job in jobs:
        for module in _active():
            wrap = module.wraps.get(job_name(job))
            if wrap is not None:
                job = wrap(job)
        result.append(job)
    return result


def worker_functions(jobs: list[Any]) -> list[Any]:
    return _wrapped(jobs) + [job for module in _active() for job in module.worker_functions]


def worker_cron_jobs(jobs: list[Any]) -> list[Any]:
    return jobs + [job for module in _active() for job in module.worker_cron_jobs]


def image_worker_functions(jobs: list[Job]) -> list[Any]:
    return _wrapped(jobs) + [job for module in _active() for job in module.image_functions]


def background_provider(name: str) -> Any | None:
    """The provider for a BG_REMOVAL_PROVIDER value the core does not know, or None."""
    for module in MODULES:
        build = module.background_providers.get(name)
        if build is not None:
            return build()
    return None


def features() -> dict[str, Any]:
    result: dict[str, Any] = {}
    for module in MODULES:
        if module.features is None:
            continue
        try:
            result.update(module.features())
        except Exception:
            logger.exception("Custom module %s could not report its features", module.name)
    return result


def analysis_photo(item: Any, core_photo: Path) -> Path:
    """The photo AI tagging should look at, given the one the core would use."""
    for module in _active():
        if module.analysis_photo is not None:
            return module.analysis_photo(item) or core_photo
    return core_photo


def analysis_run_scope(user_id: Any, core_scope: tuple[Any, ...]) -> tuple[Any, ...]:
    """Which items count towards the analysis run in the progress banner."""
    for module in _active():
        if module.analysis_run_scope is not None:
            return module.analysis_run_scope(user_id)
    return core_scope


async def photo_replaced(db: Any, item: Any) -> None:
    for module in _active():
        if module.on_photo_replaced is None:
            continue
        try:
            await module.on_photo_replaced(db, item)
        except Exception:
            logger.exception("Custom module %s failed on a replaced photo", module.name)
