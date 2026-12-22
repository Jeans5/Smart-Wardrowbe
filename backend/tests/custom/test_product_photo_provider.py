"""The Gemini provider on its own: prompt, request, response parsing, retries, fallbacks."""

import base64
import json
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app.custom.modules.product_photo import jobs
from app.custom.modules.product_photo import provider as provider_module
from app.custom.modules.product_photo.context import PhotoContext, current_photo
from app.custom.modules.product_photo.provider import (
    GeminiProductPhotoProvider,
    ProductPhotoError,
    build_prompt,
    extract_image,
)
from app.models.item import ClothingItem

RED = (220, 20, 20)
GREEN = (10, 200, 30)


def _png_b64(color=RED, size=(64, 64)) -> str:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _jpeg_bytes(size=(400, 600), color=GREEN) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


def _image_response(color=RED, extra_parts=None) -> dict:
    parts = list(extra_parts or [])
    parts.append({"inlineData": {"mimeType": "image/png", "data": _png_b64(color)}})
    return {"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}]}


class _Recorder:
    """A MockTransport handler that replays queued responses and keeps every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        status, body = response
        return httpx.Response(status, json=body)

    def body(self, index=-1) -> dict:
        return json.loads(self.requests[index].content)


def _provider(recorder, **kwargs) -> GeminiProductPhotoProvider:
    defaults = {"api_key": "secret", "model": "gemini-3.1-flash-image-preview"}
    defaults.update(kwargs)
    return GeminiProductPhotoProvider(transport=httpx.MockTransport(recorder), **defaults)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(provider_module.time, "sleep", lambda _s: None)


class TestPrompt:
    def test_white_background_is_named_explicitly(self):
        prompt = build_prompt((255, 255, 255))
        assert "pure white (#FFFFFF)" in prompt
        assert "ironed" in prompt
        assert "Do not add, remove, redesign or recolour anything" in prompt

    def test_other_colour_and_hint(self):
        prompt = build_prompt((0, 0, 0), hint="- Item: blazer\n- Material: wool")
        assert "#000000" in prompt
        assert prompt.endswith("the photo wins):\n- Item: blazer\n- Material: wool")

    def test_fabric_gets_its_own_instructions(self):
        prompt = build_prompt((255, 255, 255))
        assert "The fabric matters most." in prompt
        assert "weave or knit" in prompt
        assert "does not remove the fabric's own texture" in prompt

    def test_close_up_is_explained_only_when_sent(self):
        assert "second image is a close-up" in build_prompt((255, 255, 255), close_up=True)
        assert "second image" not in build_prompt((255, 255, 255))


class TestExtractImage:
    def test_takes_the_last_non_thought_image(self):
        payload = _image_response(
            RED,
            extra_parts=[
                {"text": "thinking"},
                {"thought": True, "inlineData": {"mimeType": "image/png", "data": _png_b64(GREEN)}},
            ],
        )
        payload["candidates"][0]["content"]["parts"].append(
            {"thought": True, "inlineData": {"mimeType": "image/png", "data": _png_b64(GREEN)}}
        )
        image = extract_image(payload)
        assert image.mode == "RGBA"
        assert image.getpixel((5, 5))[:3] == RED

    def test_blocked_prompt_is_not_retryable(self):
        with pytest.raises(ProductPhotoError) as exc:
            extract_image({"promptFeedback": {"blockReason": "SAFETY"}})
        assert not isinstance(exc.value, provider_module._RetryableError)

    def test_safety_finish_reason_is_not_retryable(self):
        payload = {"candidates": [{"content": {"parts": []}, "finishReason": "IMAGE_SAFETY"}]}
        with pytest.raises(ProductPhotoError) as exc:
            extract_image(payload)
        assert not isinstance(exc.value, provider_module._RetryableError)
        assert "IMAGE_SAFETY" in str(exc.value)

    def test_text_only_answer_is_retryable(self):
        payload = {"candidates": [{"content": {"parts": [{"text": "Sure!"}]}}]}
        with pytest.raises(provider_module._RetryableError):
            extract_image(payload)


class TestGeminiProvider:
    def test_request_shape(self):
        recorder = _Recorder((200, _image_response()))
        result = _provider(recorder).generate(
            Image.new("RGB", (3000, 2000), GREEN), hint="red shirt"
        )

        assert result.mode == "RGBA"
        assert result.getpixel((1, 1))[:3] == RED
        request = recorder.requests[0]
        assert request.url.path == "/v1beta/models/gemini-3.1-flash-image-preview:generateContent"
        assert request.headers["x-goog-api-key"] == "secret"
        assert "key=" not in str(request.url)  # never in the URL, which gets logged
        body = recorder.body()
        text, image, close_up = body["contents"][0]["parts"]
        assert text["text"].endswith("\nred shirt")
        assert "second image is a close-up" in text["text"]
        assert image["inlineData"]["mimeType"] == "image/jpeg"
        sent = Image.open(BytesIO(base64.b64decode(image["inlineData"]["data"])))
        assert max(sent.size) == provider_module.INPUT_MAX_PX
        crop = Image.open(BytesIO(base64.b64decode(close_up["inlineData"]["data"])))
        # 30% of the 2000px short side, at the camera's own resolution.
        assert crop.size == (600, 600)
        assert body["generationConfig"] == {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "1:1", "imageSize": "1K"},
        }

    def test_transient_errors_are_retried(self):
        recorder = _Recorder(
            (503, {"error": {"message": "overloaded"}}),
            (429, {"error": {"message": "slow down"}}),
            (200, _image_response()),
        )
        _provider(recorder).generate(Image.new("RGB", (10, 10)))
        assert len(recorder.requests) == 3

    def test_timeouts_are_retried(self):
        recorder = _Recorder(httpx.ReadTimeout("slow"), (200, _image_response()))
        _provider(recorder).generate(Image.new("RGB", (10, 10)))
        assert len(recorder.requests) == 2

    def test_gives_up_after_three_attempts(self):
        recorder = _Recorder((503, {"error": {"message": "overloaded"}}))
        with pytest.raises(ProductPhotoError, match="overloaded"):
            _provider(recorder).generate(Image.new("RGB", (10, 10)))
        assert len(recorder.requests) == provider_module.MAX_ATTEMPTS

    def test_bad_key_fails_at_once_with_a_billing_hint(self):
        recorder = _Recorder((403, {"error": {"message": "API key not valid"}}))
        with pytest.raises(ProductPhotoError, match="billing"):
            _provider(recorder).generate(Image.new("RGB", (10, 10)))
        assert len(recorder.requests) == 1

    def test_unknown_model_falls_back_and_remembers(self):
        recorder = _Recorder(
            (404, {"error": {"message": "models/x is not found"}}),
            (200, _image_response()),
            (200, _image_response()),
        )
        provider = _provider(recorder, model="gemini-made-up")
        provider.generate(Image.new("RGB", (10, 10)))
        provider.generate(Image.new("RGB", (10, 10)))

        paths = [r.url.path for r in recorder.requests]
        assert paths[0].endswith("/gemini-made-up:generateContent")
        assert paths[1].endswith(f"/{provider_module.FALLBACK_PHOTO_MODELS[0]}:generateContent")
        assert paths[2] == paths[1]

    def test_every_model_unknown_is_an_error(self):
        recorder = _Recorder((404, {"error": {"message": "not found"}}))
        with pytest.raises(ProductPhotoError, match="not available"):
            _provider(recorder).generate(Image.new("RGB", (10, 10)))
        assert len(recorder.requests) == 1 + len(provider_module.FALLBACK_PHOTO_MODELS) - 1

    def test_rejected_image_config_is_simplified(self):
        recorder = _Recorder(
            (400, {"error": {"message": "Unknown name \"imageSize\" at 'generation_config'"}}),
            (400, {"error": {"message": "image_config is not supported"}}),
            (200, _image_response()),
        )
        _provider(recorder).generate(Image.new("RGB", (10, 10)))
        configs = [recorder.body(i)["generationConfig"] for i in range(3)]
        assert configs[0]["imageConfig"] == {"aspectRatio": "1:1", "imageSize": "1K"}
        assert configs[1]["imageConfig"] == {"aspectRatio": "1:1"}
        assert "imageConfig" not in configs[2]

    def test_other_bad_requests_are_not_retried(self):
        recorder = _Recorder((400, {"error": {"message": "Request contains an invalid argument."}}))
        with pytest.raises(ProductPhotoError, match="400"):
            _provider(recorder).generate(Image.new("RGB", (10, 10)))
        assert len(recorder.requests) == 1

    def test_stays_inside_its_time_budget(self):
        recorder = _Recorder((503, {"error": {"message": "overloaded"}}))
        with pytest.raises(ProductPhotoError):
            _provider(recorder, total_budget=1).generate(Image.new("RGB", (10, 10)))
        assert recorder.requests == []

    def test_remove_is_the_white_background_redraw(self):
        recorder = _Recorder((200, _image_response()))
        _provider(recorder).remove(Image.new("RGB", (10, 10)))
        assert "pure white" in recorder.body()["contents"][0]["parts"][0]["text"]


class TestFabricCloseUp:
    def test_small_photos_get_none(self):
        assert provider_module.fabric_close_up(Image.new("RGB", (800, 1200))) is None

    def test_crop_is_centred_and_sized(self):
        image = Image.new("RGB", (2000, 3000), GREEN)
        image.paste(RED, (900, 1400, 1100, 1600))
        crop = provider_module.fabric_close_up(image)
        assert crop.size == (600, 600)
        assert crop.getpixel((300, 300)) == RED
        assert crop.getpixel((5, 5)) == GREEN

    def test_small_photo_sends_no_close_up(self):
        recorder = _Recorder((200, _image_response()))
        _provider(recorder).generate(Image.new("RGB", (400, 600)))
        parts = recorder.body()["contents"][0]["parts"]
        assert len(parts) == 2
        assert "second image" not in parts[0]["text"]


class TestHint:
    def test_describes_the_item(self):
        item = ClothingItem(
            type="shoes",
            subtype="sneakers",
            primary_color="white",
            pattern="solid",
            material="leather",
        )
        assert jobs.product_photo_hint(item) == (
            "- Item: sneakers\n- Material: leather\n- Pattern: solid\n- Colours: white"
        )

    def test_adds_all_colours_and_the_description(self):
        item = ClothingItem(
            type="shirt",
            primary_color="burgundy",
            colors=["burgundy", "dark_red"],
            ai_description="  Dit is een bordeauxrode\n overhemd met opstaande kraag. ",
        )
        assert jobs.product_photo_hint(item) == (
            "- Item: shirt\n- Colours: burgundy, dark red\n"
            "- Description: Dit is een bordeauxrode overhemd met opstaande kraag."
        )

    def test_long_description_is_cut(self):
        item = ClothingItem(type="shirt", ai_description="x" * 1000)
        line = jobs.product_photo_hint(item).splitlines()[-1]
        assert len(line) == len("- Description: ") + jobs.HINT_DESCRIPTION_MAX

    def test_nothing_known_means_no_hint(self):
        assert jobs.product_photo_hint(ClothingItem(type="unknown")) is None


class TestContext:
    """What jobs.py passes along around the core's plain remove(image) call."""

    def _sent(self, recorder) -> tuple[str, Image.Image]:
        text, image = recorder.body()["contents"][0]["parts"][:2]
        return text["text"], Image.open(BytesIO(base64.b64decode(image["inlineData"]["data"])))

    def test_uses_the_original_the_hint_and_the_colour(self, tmp_path):
        original = tmp_path / "taken.jpg"
        original.write_bytes(_jpeg_bytes(color=GREEN))
        recorder = _Recorder((200, _image_response()))
        token = current_photo.set(PhotoContext(original, "- Item: blazer", (0, 0, 0)))
        try:
            _provider(recorder).remove(Image.new("RGB", (400, 600), RED))
        finally:
            current_photo.reset(token)
        text, sent = self._sent(recorder)
        assert "#000000" in text
        assert text.endswith("- Item: blazer")
        assert sent.getpixel((10, 10))[1] > 150  # the green original, not the red redraw

    def test_a_lost_original_falls_back_to_the_current_photo(self, tmp_path):
        recorder = _Recorder((200, _image_response()))
        token = current_photo.set(PhotoContext(tmp_path / "gone.jpg", None, (255, 255, 255)))
        try:
            _provider(recorder).remove(Image.new("RGB", (400, 600), RED))
        finally:
            current_photo.reset(token)
        assert self._sent(recorder)[1].getpixel((10, 10))[0] > 150
