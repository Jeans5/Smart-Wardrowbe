"""Product photos through the core's real code: upload, tagging, the image job, restore.

Only Gemini itself is faked. These are the tests that show whether an upstream update still
carries the feature, so they go through the real workers, endpoints, database and queue.
"""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
import pytest_asyncio
from arq import create_pool
from arq.worker import Worker
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select

from app.config import Settings
from app.custom import core, plugs
from app.custom.modules.product_photo import MODULE, build_provider, jobs, settings
from app.custom.modules.product_photo.provider import (
    GeminiProductPhotoProvider,
    ProductPhotoError,
)
from app.models.item import ClothingItem, ItemStatus, ProcessingKind
from app.services import background_removal as core_background
from app.services.ai_service import ClothingTags
from app.services.image_service import ImageService
from app.workers import tagging
from app.workers.background_removal import remove_item_background_job
from app.workers.queues import IMAGE_QUEUE, TAGGING_QUEUE
from app.workers.settings import get_redis_settings
from app.workers.tagging import tag_item_image

RED = (220, 20, 20)
GREEN = (10, 200, 30)
BLUE = (20, 20, 220)


def _jpeg(color=GREEN, size=(400, 600)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


class _FakeRedraw(GeminiProductPhotoProvider):
    """Real context handling, no request: records its input and paints one colour."""

    def __init__(self, color=RED, fail=False):
        super().__init__(api_key="k", model="m")
        self.color = color
        self.fail = fail
        self.seen: list[tuple] = []
        self.hints: list[str | None] = []

    def generate(self, image, bg_color=(255, 255, 255), hint=None):
        self.seen.append(image.convert("RGB").getpixel((image.width // 2, image.height // 2)))
        self.hints.append(hint)
        if self.fail:
            raise ProductPhotoError("nope")
        return Image.new("RGBA", (256, 256), (*self.color, 255))


def _near(a, b, tolerance=12) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b, strict=False))


def _center(relative_path: str) -> tuple:
    image = Image.open(core.storage_file(relative_path)).convert("RGB")
    return image.getpixel((image.width // 2, image.height // 2))


@pytest.fixture
def photos_on(monkeypatch):
    """Switch the feature on, with a fake Gemini. Yields the function that swaps the fake."""
    monkeypatch.setattr(
        core, "get_settings", lambda: Settings(bg_removal_provider="gemini", ai_api_key="test-key")
    )
    settings.get_product_photo_settings.cache_clear()

    def use(fake: _FakeRedraw) -> _FakeRedraw:
        monkeypatch.setattr(core_background, "_provider", fake)
        return fake

    use(_FakeRedraw())
    yield use
    settings.get_product_photo_settings.cache_clear()


@pytest.fixture
def ai(monkeypatch):
    class _StubAI:
        photos: list[str] = []

        def __init__(self, *args, **kwargs):
            pass

        async def analyze_image(self, path, *args, **kwargs):
            _StubAI.photos.append(str(path))
            return ClothingTags(
                type="shirt",
                primary_color="blue",
                colors=["blue"],
                material="cotton",
                confidence=0.9,
            )

    _StubAI.photos = []
    monkeypatch.setattr(tagging, "AIService", _StubAI)
    monkeypatch.setattr(tagging, "_tagging_call_budget", lambda _service: 30)
    return _StubAI


@pytest_asyncio.fixture
async def redis():
    pool = await create_pool(get_redis_settings())
    await pool.flushdb()
    yield pool
    await pool.flushdb()
    await pool.aclose()


async def _run_queue(redis, session_maker, functions, queue: str) -> None:
    """Drain one queue with a real arq worker, the way the running app does."""
    worker = Worker(
        functions=functions,
        redis_pool=redis,
        queue_name=queue,
        burst=True,
        poll_delay=0.01,
        max_tries=1,
        handle_signals=False,
        ctx={"db_session_factory": session_maker},
    )
    # The pool is the test's own; the worker would close it.
    with patch.object(redis, "close", new_callable=AsyncMock):
        await worker.async_run()


async def _run_workers(redis, session_maker) -> None:
    await _run_queue(redis, session_maker, plugs.worker_functions([tag_item_image]), TAGGING_QUEUE)
    await _run_queue(
        redis,
        session_maker,
        plugs.image_worker_functions([remove_item_background_job]),
        IMAGE_QUEUE,
    )


async def _make_item(db_session, user, color=GREEN, **overrides) -> ClothingItem:
    paths = await ImageService().process_and_store(
        user_id=user.id, image_data=_jpeg(color), original_filename="test.jpg"
    )
    values = {
        "user_id": user.id,
        "type": "blazer",
        "primary_color": "navy",
        "material": "wool",
        "image_path": paths["image_path"],
        "medium_path": paths["medium_path"],
        "thumbnail_path": paths["thumbnail_path"],
        "image_hash": paths["image_hash"],
        "status": ItemStatus.ready,
        "ai_processed": True,
        **overrides,
    }
    item = ClothingItem(**values)
    db_session.add(item)
    await db_session.commit()
    await db_session.refresh(item)
    return item


async def _get(db_session, item_id) -> ClothingItem:
    await db_session.rollback()
    db_session.expire_all()
    result = await db_session.execute(select(ClothingItem).where(ClothingItem.id == item_id))
    return result.scalar_one()


class TestUploadToProductPhoto:
    @pytest.mark.asyncio
    async def test_a_new_upload_ends_as_a_product_photo(
        self, client: AsyncClient, auth_headers, db_session, session_maker, redis, ai, photos_on
    ):
        fake = photos_on(_FakeRedraw(RED))
        response = await client.post(
            "/api/v1/items",
            files={"image": ("shirt.jpg", _jpeg(GREEN), "image/jpeg")},
            headers=auth_headers,
        )
        assert response.status_code == 201, response.json()
        item_id = response.json()["id"]
        taken = response.json()["image_path"]

        await _run_workers(redis, session_maker)

        item = await _get(db_session, item_id)
        assert item.type == "shirt"
        assert item.status == ItemStatus.ready
        assert item.processing_kind is None
        assert item.original_image_path == taken
        assert _near(_center(item.image_path), RED)
        assert _near(_center(item.original_image_path), GREEN)
        # The redraw saw the real photo and was told what the analysis found.
        assert len(fake.seen) == 1
        assert _near(fake.seen[0], GREEN)
        assert "- Item: shirt" in fake.hints[0]
        assert "- Material: cotton" in fake.hints[0]
        # The progress banner can still tell how long the analysis took.
        assert item.ai_started_at is not None
        assert item.ai_completed_at >= item.ai_started_at

    @pytest.mark.asyncio
    async def test_a_failed_redraw_keeps_the_photo_as_taken(
        self, client: AsyncClient, auth_headers, db_session, session_maker, redis, ai, photos_on
    ):
        photos_on(_FakeRedraw(fail=True))
        response = await client.post(
            "/api/v1/items",
            files={"image": ("shirt.jpg", _jpeg(GREEN), "image/jpeg")},
            headers=auth_headers,
        )
        item_id = response.json()["id"]
        await _run_workers(redis, session_maker)

        item = await _get(db_session, item_id)
        assert item.type == "shirt"
        assert item.status == ItemStatus.ready
        assert item.processing_kind is None
        assert item.original_image_path is None
        assert _near(_center(item.image_path), GREEN)

    @pytest.mark.asyncio
    async def test_switched_off_leaves_the_photo_alone(
        self,
        client: AsyncClient,
        auth_headers,
        db_session,
        session_maker,
        redis,
        ai,
        photos_on,
        monkeypatch,
    ):
        monkeypatch.setenv("PRODUCT_PHOTO_AUTO", "false")
        settings.get_product_photo_settings.cache_clear()
        fake = photos_on(_FakeRedraw())
        response = await client.post(
            "/api/v1/items",
            files={"image": ("shirt.jpg", _jpeg(GREEN), "image/jpeg")},
            headers=auth_headers,
        )
        await _run_workers(redis, session_maker)
        item = await _get(db_session, response.json()["id"])
        assert item.status == ItemStatus.ready
        assert item.original_image_path is None
        assert fake.seen == []


class TestAnalysingAgain:
    @pytest.mark.asyncio
    async def test_reads_the_taken_photo_and_makes_no_second_redraw(
        self,
        client: AsyncClient,
        auth_headers,
        db_session,
        session_maker,
        test_user,
        redis,
        ai,
        photos_on,
    ):
        item = await _make_item(db_session, test_user)
        original = item.image_path
        response = await client.post(
            f"/api/v1/items/{item.id}/remove-background",
            json={"bg_color": "#FFFFFF"},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.json()
        await _run_workers(redis, session_maker)
        assert (await _get(db_session, item.id)).original_image_path == original

        fake = photos_on(_FakeRedraw(BLUE))
        response = await client.post(f"/api/v1/items/{item.id}/analyze", headers=auth_headers)
        assert response.status_code == 200, response.json()
        await _run_workers(redis, session_maker)
        assert ai.photos == [str(core.storage_file(original))]
        assert fake.seen == []

    @pytest.mark.asyncio
    async def test_an_older_item_without_product_photo_stays_as_it_is(
        self,
        client: AsyncClient,
        auth_headers,
        db_session,
        session_maker,
        test_user,
        redis,
        ai,
        photos_on,
    ):
        fake = photos_on(_FakeRedraw())
        item = await _make_item(db_session, test_user)
        await client.post(f"/api/v1/items/{item.id}/analyze", headers=auth_headers)
        await _run_workers(redis, session_maker)
        assert len(ai.photos) == 1
        assert fake.seen == []


class TestByHand:
    async def _press(self, client, auth_headers, item, redis, session_maker):
        response = await client.post(
            f"/api/v1/items/{item.id}/remove-background",
            json={"bg_color": "#FFFFFF"},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.json()
        await _run_workers(redis, session_maker)

    @pytest.mark.asyncio
    async def test_a_repeat_starts_from_the_taken_photo_and_undo_restores_it(
        self, client, auth_headers, db_session, session_maker, test_user, redis, photos_on
    ):
        item = await _make_item(db_session, test_user, color=GREEN)
        await self._press(client, auth_headers, item, redis, session_maker)
        assert _near(_center((await _get(db_session, item.id)).image_path), RED)

        second = photos_on(_FakeRedraw(BLUE))
        await self._press(client, auth_headers, item, redis, session_maker)
        assert _near(second.seen[0], GREEN)  # not the red first redraw
        assert "- Material: wool" in second.hints[0]
        assert _near(_center((await _get(db_session, item.id)).image_path), BLUE)

        response = await client.post(
            f"/api/v1/items/{item.id}/restore-original", headers=auth_headers
        )
        assert response.status_code == 200, response.json()
        restored = await _get(db_session, item.id)
        assert restored.original_image_path is None
        assert _near(_center(restored.image_path), GREEN)

    @pytest.mark.asyncio
    async def test_a_failure_by_hand_is_shown_and_can_be_retried(
        self, client, auth_headers, db_session, session_maker, test_user, redis, photos_on
    ):
        photos_on(_FakeRedraw(fail=True))
        item = await _make_item(db_session, test_user)
        await self._press(client, auth_headers, item, redis, session_maker)
        failed = await _get(db_session, item.id)
        assert failed.status == ItemStatus.error
        assert failed.processing_kind == ProcessingKind.background_removal

        photos_on(_FakeRedraw(RED))
        await self._press(client, auth_headers, item, redis, session_maker)
        done = await _get(db_session, item.id)
        assert done.status == ItemStatus.ready
        assert _near(_center(done.image_path), RED)

    @pytest.mark.asyncio
    async def test_photos_made_before_the_upstream_rewrite_still_work(
        self, client, auth_headers, db_session, session_maker, test_user, redis, photos_on
    ):
        """0.1.x kept the taken photo as <name>_orig.jpg next to the redraw."""
        item = await _make_item(db_session, test_user, color=RED)
        old_backup = item.image_path.rsplit(".", 1)[0] + "_orig.jpg"
        core.storage_file(old_backup).write_bytes(_jpeg(GREEN))
        item.original_image_path = old_backup
        await db_session.commit()

        fake = photos_on(_FakeRedraw(BLUE))
        await self._press(client, auth_headers, item, redis, session_maker)
        assert _near(fake.seen[0], GREEN)
        assert (await _get(db_session, item.id)).original_image_path == old_backup

        response = await client.post(
            f"/api/v1/items/{item.id}/restore-original", headers=auth_headers
        )
        assert response.status_code == 200, response.json()
        assert _near(_center((await _get(db_session, item.id)).image_path), GREEN)


class TestReplacedPhoto:
    async def _replace(self, client, auth_headers, item):
        return await client.put(
            f"/api/v1/items/{item.id}/image",
            files={"image": ("new.jpg", _jpeg(BLUE), "image/jpeg")},
            headers=auth_headers,
        )

    @pytest.mark.asyncio
    async def test_gets_a_product_photo_too(
        self, client, auth_headers, db_session, session_maker, test_user, redis, photos_on
    ):
        fake = photos_on(_FakeRedraw(RED))
        item = await _make_item(db_session, test_user)
        response = await self._replace(client, auth_headers, item)
        assert response.status_code == 200, response.json()
        assert response.json()["status"] == "processing"
        assert response.json()["processing_kind"] == "background_removal"
        await _run_workers(redis, session_maker)
        assert _near(fake.seen[0], BLUE)
        assert _near(_center((await _get(db_session, item.id)).image_path), RED)

    @pytest.mark.asyncio
    async def test_a_queue_that_is_down_does_not_fail_the_replacement(
        self, client, auth_headers, db_session, test_user, photos_on, monkeypatch
    ):
        monkeypatch.setattr(core, "create_pool", AsyncMock(side_effect=ConnectionError("down")))
        item = await _make_item(db_session, test_user)
        response = await self._replace(client, auth_headers, item)
        assert response.status_code == 200, response.json()
        assert response.json()["status"] == "ready"

    @pytest.mark.asyncio
    async def test_without_the_feature_nothing_happens(
        self, client, auth_headers, db_session, test_user, redis
    ):
        item = await _make_item(db_session, test_user)
        response = await self._replace(client, auth_headers, item)
        assert response.json()["status"] == "ready"
        assert await redis.zcard(IMAGE_QUEUE) == 0


class TestQueueing:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "overrides",
        [
            {"status": ItemStatus.error},
            {"status": ItemStatus.processing, "ai_job_id": "busy"},
            {"original_image_path": "already/done.jpg"},
        ],
    )
    async def test_skips_items_that_are_busy_or_already_done(
        self, db_session, test_user, photos_on, overrides
    ):
        item = await _make_item(db_session, test_user, **overrides)
        redis = AsyncMock()
        assert await jobs.queue_auto_photo(redis, db_session, item) is False
        redis.enqueue_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_failed_enqueue_puts_the_item_back(self, db_session, test_user, photos_on):
        item = await _make_item(db_session, test_user)
        redis = AsyncMock()
        redis.enqueue_job.side_effect = ConnectionError("redis down")
        assert await jobs.queue_auto_photo(redis, db_session, item) is False
        after = await _get(db_session, item.id)
        assert after.status == ItemStatus.ready
        assert after.processing_kind is None
        assert after.ai_job_id is None

    @pytest.mark.asyncio
    async def test_trouble_around_the_analysis_never_undoes_it(self, photos_on):
        """No Redis, no database: the core job's own result still comes back."""

        async def tag_item_image(ctx, item_id, image_path):
            return {"status": "success"}

        wrapped = jobs.wrap_tagging(tag_item_image)
        assert await wrapped({}, str(uuid4()), "x.jpg") == {"status": "success"}


class TestProgressBanner:
    @pytest.mark.asyncio
    async def test_an_item_getting_its_photo_still_counts_as_analysed(
        self, client: AsyncClient, auth_headers, db_session, test_user, photos_on
    ):
        await _make_item(
            db_session, test_user, status=ItemStatus.processing, ai_processed=False, type="unknown"
        )
        await _make_item(
            db_session,
            test_user,
            status=ItemStatus.processing,
            processing_kind=ProcessingKind.background_removal,
            # After the run's anchor, the waiting item's created_at.
            ai_completed_at=datetime.now(UTC) + timedelta(seconds=5),
        )
        data = (await client.get("/api/v1/items/tagging-progress", headers=auth_headers)).json()
        assert data["processing"] == 1
        assert data["batch_completed"] == 1
        assert data["batch_total"] == 2


class TestProviderAndFeatures:
    @pytest.fixture
    def core_settings(self, monkeypatch):
        """Settings as the core and the custom layer both read them, no provider built yet."""

        def use(**values):
            config = Settings(**values)
            monkeypatch.setattr(core, "get_settings", lambda: config)
            monkeypatch.setattr(core_background, "get_settings", lambda: config)
            monkeypatch.setattr(core_background, "_provider", None)
            settings.get_product_photo_settings.cache_clear()
            return config

        yield use
        settings.get_product_photo_settings.cache_clear()

    def test_the_core_builds_our_provider_for_gemini(self, core_settings):
        config = core_settings(bg_removal_provider="gemini", ai_api_key="test-key")
        provider = core_background.get_provider()
        assert isinstance(provider, GeminiProductPhotoProvider)
        assert provider.api_key == "test-key"
        assert provider.total_budget == config.image_job_timeout - 30

    def test_options_come_from_the_environment(self, core_settings, monkeypatch):
        monkeypatch.setenv("PRODUCT_PHOTO_API_KEY", "own-key")
        monkeypatch.setenv("PRODUCT_PHOTO_MODEL", "gemini-next")
        monkeypatch.setenv("PRODUCT_PHOTO_IMAGE_SIZE", "2K")
        core_settings(bg_removal_provider="gemini", ai_api_key="test-key")
        provider = build_provider()
        assert (provider.api_key, provider.model, provider.image_size) == (
            "own-key",
            "gemini-next",
            "2K",
        )

    def test_a_missing_key_is_a_config_error(self, core_settings):
        core_settings(bg_removal_provider="gemini")
        with pytest.raises(ValueError, match="API key"):
            core_background.get_provider()

    @pytest.mark.parametrize(
        ("values", "expected"),
        [
            ({"bg_removal_provider": "gemini", "ai_api_key": "k"}, True),
            ({"bg_removal_provider": "gemini"}, False),
            ({"bg_removal_provider": "rembg", "ai_api_key": "k"}, False),
        ],
    )
    @pytest.mark.asyncio
    async def test_the_frontend_is_told(self, client: AsyncClient, core_settings, values, expected):
        core_settings(**values)
        data = (await client.get("/api/v1/health/features")).json()
        assert data["product_photo"] is expected
        assert data["product_photo_auto"] is expected

    def test_is_off_without_gemini(self, core_settings):
        core_settings(bg_removal_provider="rembg")
        assert MODULE.active() is False
