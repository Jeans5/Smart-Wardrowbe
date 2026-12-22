"""Guards on the seams between the core and custom/.

When one of these fails after taking in an upstream update, the update moved something the
custom layer holds on to. The message says which plug; CUSTOM.md says how to put it back.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from httpx import ASGITransport, AsyncClient

from app.custom import core, plugs
from app.custom.module import CustomModule
from app.custom.modules import MODULES
from app.workers.background_removal import remove_item_background_job
from app.workers.image_worker import ImageWorkerSettings
from app.workers.tagging import tag_item_image
from app.workers.worker import WorkerSettings

APP = Path(__file__).resolve().parents[2] / "app"
CUSTOM = APP / "custom"

# Every line the core needs for the custom layer to work. A merge that takes the upstream side
# of one of these files silently unplugs a feature; this list makes that loud.
PLUGS = {
    "api/router.py": "plugs.extend_api(api_router)",
    "api/items.py": "await plugs.photo_replaced(db, item)",
    "api/health.py": "features.update(plugs.features())",
    "services/background_removal.py": "plugs.background_provider(name)",
    "workers/worker.py": "functions = plugs.worker_functions(functions)",
    "workers/image_worker.py": "functions = plugs.image_worker_functions(functions)",
    "workers/tagging.py": "path = plugs.analysis_photo(item, path)",
}
EXTRA_PLUGS = [
    ("api/items.py", "plugs.analysis_run_scope(current_user.id, _tagging_scope(current_user.id))"),
    ("workers/worker.py", "cron_jobs = plugs.worker_cron_jobs(cron_jobs)"),
]


@pytest.mark.parametrize(("path", "line"), [*PLUGS.items(), *EXTRA_PLUGS])
def test_the_core_still_calls_the_plug(path, line):
    assert line in (APP / path).read_text(), f"{path} lost its plug: {line}"


def test_the_core_uses_nothing_but_the_plugs():
    offenders = []
    for path in APP.rglob("*.py"):
        if CUSTOM in path.parents:
            continue
        for line in re.findall(r"^\s*(?:from|import) app\.custom.*$", path.read_text(), re.M):
            if line.strip() != "from app.custom import plugs":
                offenders.append(f"{path.relative_to(APP)}: {line.strip()}")
    assert offenders == []


def test_only_the_adapter_imports_core_code():
    offenders = []
    for path in CUSTOM.rglob("*.py"):
        if path == CUSTOM / "core.py":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            offenders += [
                f"{path.relative_to(CUSTOM)}: {name}"
                for name in names
                if name.split(".")[0] == "app" and not name.startswith("app.custom")
            ]
    assert offenders == [], "go through app/custom/core.py instead"


def test_every_wrapped_job_still_exists_in_the_core():
    known = {plugs.job_name(job) for job in WorkerSettings.functions}
    known |= {plugs.job_name(job) for job in ImageWorkerSettings.functions}
    for module in MODULES:
        missing = set(module.wraps) - known
        assert not missing, f"{module.name} wraps jobs the core no longer has: {missing}"


def test_wrapping_keeps_the_name_the_core_queues_jobs_under(monkeypatch):
    module = MODULES[0]
    monkeypatch.setattr(core, "background_removal_provider", lambda: "gemini")
    assert module.active()
    [tagging] = plugs.worker_functions([tag_item_image])
    [background] = plugs.image_worker_functions([remove_item_background_job])
    assert tagging is not tag_item_image
    assert background is not remove_item_background_job
    assert plugs.job_name(tagging) == "tag_item_image"
    assert plugs.job_name(background) == "remove_item_background_job"


def test_switched_off_the_core_gets_its_own_jobs_back(monkeypatch):
    monkeypatch.setattr(core, "background_removal_provider", lambda: "rembg")
    assert plugs.worker_functions([tag_item_image]) == [tag_item_image]
    scope = ("the core's own conditions",)
    assert plugs.analysis_run_scope("user", scope) is scope


@pytest.mark.asyncio
async def test_a_new_module_plugs_in_everywhere(monkeypatch):
    """What a new feature starts from: only a name, plus the parts it needs."""

    async def nightly(ctx):
        return None

    router = APIRouter()

    @router.get("/hello")
    async def hello() -> dict[str, str]:
        return {"hello": "world"}

    module = CustomModule(name="example", router=router, worker_functions=(nightly,))
    monkeypatch.setattr(plugs, "MODULES", (module,))
    api = FastAPI()
    plugs.extend_api(api)
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as client:
        assert (await client.get("/custom/example/hello")).json() == {"hello": "world"}
    assert plugs.worker_functions([]) == [nightly]
    assert plugs.background_provider("example") is None
    assert plugs.features() == {}


@pytest.mark.asyncio
async def test_a_broken_module_does_not_break_the_core(monkeypatch):
    def broken(*_args):
        raise RuntimeError("bug")

    async def broken_async(*_args):
        raise RuntimeError("bug")

    module = CustomModule(name="broken", features=broken, on_photo_replaced=broken_async)
    monkeypatch.setattr(plugs, "MODULES", (module,))
    assert plugs.features() == {}
    await plugs.photo_replaced(None, None)


def test_dutch_is_a_supported_language():
    from app.utils.locale import is_supported_locale, language_name

    assert is_supported_locale("nl")
    assert language_name("nl") == "Dutch"


def test_every_part_starts_on_its_own():
    """The API and both workers import in a fresh process, with product photos on.

    The plugs run at import time there, so a circular import would only show up like this.
    """
    env = {**os.environ, "BG_REMOVAL_PROVIDER": "gemini", "AI_API_KEY": "k"}
    for target in ("app.main", "app.workers.worker", "app.workers.image_worker"):
        done = subprocess.run(
            [sys.executable, "-c", f"import {target}"],
            env=env,
            cwd=APP.parent,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr
