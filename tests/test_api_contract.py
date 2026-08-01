from __future__ import annotations

import os
import warnings
from unittest.mock import MagicMock, patch

warnings.filterwarnings(
    "ignore",
    message="Using `httpx` with `starlette.testclient` is deprecated.*",
)

from fastapi.testclient import TestClient

from doubao_watermark_free.app import app
from doubao_watermark_free.image import ImageParseError, parse_thread_images
from doubao_watermark_free.parser import ParseFailure
from doubao_watermark_free.video import VideoParseError, parse_thread_video_candidates


client = TestClient(app)
THREAD_URL = "https://www.doubao.com/thread/xefa16d14cb6c818ea3fce85220fbcae0"
SSR_UNAVAILABLE = "DOUBAO_THREAD_SSR_UNAVAILABLE"
UPSTREAM_URL = "http://parse-upstream.test/api/parse"


def assert_parse_error(url: str, error_code: str) -> None:
    response = client.post("/api/parse", json={"url": url})
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == error_code
    assert payload["message"]


def test_rejects_video_sharing() -> None:
    assert_parse_error(
        "https://www.doubao.com/video-sharing?share_id=1&video_id=v123",
        "UNSUPPORTED_VIDEO_SHARING",
    )


def test_rejects_chat_link() -> None:
    assert_parse_error("https://www.doubao.com/chat/38434416554826754", "UNSUPPORTED_CHAT_LINK")


def test_rejects_non_doubao_link() -> None:
    assert_parse_error("https://example.com/thread/x123", "UNSUPPORTED_LINK")


def test_rejects_doubao_suffix_trap() -> None:
    assert_parse_error("https://notdoubao.com/thread/x123", "UNSUPPORTED_LINK")


def test_health() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_rejects_untrusted_media_proxy_url() -> None:
    response = client.get("/api/media", params={"url": "https://example.com/video.mp4"})
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "UNSUPPORTED_MEDIA_URL"


def test_rejects_untrusted_video_poster_url() -> None:
    response = client.get("/api/video-poster", params={"url": "https://example.com/video.mp4"})
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "UNSUPPORTED_MEDIA_URL"


def test_uses_configured_parse_upstream() -> None:
    upstream_payload = {
        "success": True,
        "source_url": THREAD_URL,
        "content_type": "image",
        "items": [],
    }
    upstream_response = MagicMock()
    upstream_response.status_code = 200
    upstream_response.headers = {"content-type": "application/json"}
    upstream_response.json.return_value = upstream_payload
    upstream_client = MagicMock()
    upstream_client.__enter__.return_value = upstream_client
    upstream_client.post.return_value = upstream_response

    with (
        patch.dict(os.environ, {"DOUBAO_PARSE_UPSTREAM_URL": UPSTREAM_URL}),
        patch("doubao_watermark_free.app.httpx.Client", return_value=upstream_client),
        patch(
            "doubao_watermark_free.app.parse_supported_link",
            side_effect=AssertionError("configured upstream must be used before the local parser"),
        ) as local_parser,
    ):
        response = client.post("/api/parse", json={"url": THREAD_URL})

    assert response.status_code == 200
    assert response.json() == upstream_payload
    local_parser.assert_not_called()
    upstream_client.post.assert_called_once()
    args, kwargs = upstream_client.post.call_args
    assert args == (UPSTREAM_URL,)
    assert kwargs["json"] == {"url": THREAD_URL}
    assert kwargs["headers"]["x-doubao-parse-upstream-hop"] == "1"


def test_parse_upstream_hop_header_prevents_recursive_forwarding() -> None:
    local_result = MagicMock()
    local_result.to_dict.return_value = {"success": True, "source_url": THREAD_URL, "items": []}

    with (
        patch.dict(os.environ, {"DOUBAO_PARSE_UPSTREAM_URL": UPSTREAM_URL}),
        patch("doubao_watermark_free.app.httpx.Client") as client_factory,
        patch("doubao_watermark_free.app.parse_supported_link", return_value=local_result) as local_parser,
    ):
        response = client.post(
            "/api/parse",
            headers={"x-doubao-parse-upstream-hop": "1"},
            json={"url": THREAD_URL},
        )

    assert response.status_code == 200
    local_parser.assert_called_once_with(THREAD_URL)
    client_factory.assert_not_called()


def test_image_parser_reports_client_render_fallback() -> None:
    response = _client_rendered_thread_response()
    upstream_client = _client_returning(response)

    with patch("doubao_watermark_free.image.httpx.Client", return_value=upstream_client):
        try:
            parse_thread_images(THREAD_URL)
        except ImageParseError as exc:
            message = str(exc)
        else:
            raise AssertionError("client-rendered thread shell must fail with an explicit diagnostic")

    assert SSR_UNAVAILABLE in message
    assert "x-modernjs-render=client" in message
    assert "x-edenx-ssr-fallback=1;reason=error" in message
    assert "content_bytes=53716" in message


def test_video_parser_reports_client_render_fallback() -> None:
    response = _client_rendered_thread_response()
    upstream_client = _client_returning(response)

    with patch("doubao_watermark_free.video.httpx.Client", return_value=upstream_client):
        try:
            parse_thread_video_candidates(THREAD_URL, decoder=MagicMock())
        except VideoParseError as exc:
            message = str(exc)
        else:
            raise AssertionError("client-rendered thread shell must fail with an explicit diagnostic")

    assert SSR_UNAVAILABLE in message
    assert "x-modernjs-render=client" in message
    assert "x-edenx-ssr-fallback=1;reason=error" in message


def test_api_surfaces_client_render_fallback_as_gateway_error() -> None:
    failure = ParseFailure(
        error_code="NO_SUPPORTED_MEDIA_FOUND",
        message="没有在这个 thread 链接里找到可下载的无水印图片或视频。",
        tested_paths=["thread_video_fplay", "thread_image_ori_raw"],
        next_check="继续排查。",
        details={
            "url": THREAD_URL,
            "video_error": f"{SSR_UNAVAILABLE}: x-modernjs-render=client",
            "image_error": f"{SSR_UNAVAILABLE}: x-modernjs-render=client",
        },
        status_code=422,
    )

    with (
        patch.dict(os.environ, {"DOUBAO_PARSE_UPSTREAM_URL": ""}),
        patch("doubao_watermark_free.app.parse_supported_link", side_effect=failure),
    ):
        response = client.post("/api/parse", json={"url": THREAD_URL})

    assert response.status_code == 502
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == SSR_UNAVAILABLE
    assert "DOUBAO_PARSE_UPSTREAM_URL" in payload["next_check"]
    assert payload["details"]["video_error"].startswith(SSR_UNAVAILABLE)


def _client_rendered_thread_response() -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.url = THREAD_URL
    response.text = "x" * 53716
    response.content = response.text.encode("utf-8")
    response.headers = {
        "x-modernjs-render": "client",
        "x-edenx-ssr-fallback": "1;reason=error",
    }
    return response


def _client_returning(response: MagicMock) -> MagicMock:
    upstream_client = MagicMock()
    upstream_client.__enter__.return_value = upstream_client
    upstream_client.get.return_value = response
    return upstream_client


if __name__ == "__main__":
    test_rejects_video_sharing()
    test_rejects_chat_link()
    test_rejects_non_doubao_link()
    test_rejects_doubao_suffix_trap()
    test_health()
    test_rejects_untrusted_media_proxy_url()
    test_rejects_untrusted_video_poster_url()
    test_uses_configured_parse_upstream()
    test_parse_upstream_hop_header_prevents_recursive_forwarding()
    test_image_parser_reports_client_render_fallback()
    test_video_parser_reports_client_render_fallback()
    test_api_surfaces_client_render_fallback_as_gateway_error()
