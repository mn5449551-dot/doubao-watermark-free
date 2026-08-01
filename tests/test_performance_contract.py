from __future__ import annotations

import importlib
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from doubao_watermark_free import parser
from doubao_watermark_free.video import VideoParseError


STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "doubao_watermark_free"
    / "static"
)
HTML = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
THREAD_URL = "https://www.doubao.com/thread/xefa16d14cb6c818ea3fce85220fbcae0"


def test_thread_page_is_fetched_once_for_video_then_image_detection() -> None:
    response = MagicMock()
    response.text = "thread html"
    response.headers = {}
    response.url = THREAD_URL
    response.status_code = 200

    upstream_client = MagicMock()
    upstream_client.__enter__.return_value = upstream_client
    upstream_client.get.return_value = response
    image_result = MagicMock()

    with (
        patch.object(parser.httpx, "Client", return_value=upstream_client),
        patch.object(
            parser,
            "parse_thread_video_response_result",
            side_effect=VideoParseError("no video"),
        ) as video_parser,
        patch.object(
            parser,
            "parse_thread_images_response",
            return_value=image_result,
        ) as image_parser,
    ):
        result = parser.parse_supported_link(THREAD_URL)

    assert result is image_result
    upstream_client.get.assert_called_once_with(THREAD_URL)
    video_parser.assert_called_once_with(THREAD_URL, response, upstream_client)
    image_parser.assert_called_once_with(THREAD_URL, response)


def test_media_proxy_reuses_the_process_http_client() -> None:
    app_module = importlib.import_module("doubao_watermark_free.app")
    media_client = MagicMock()
    stream = MagicMock()
    upstream = MagicMock()
    upstream.status_code = 206
    upstream.headers = {
        "content-type": "video/mp4",
        "content-length": "4",
        "content-range": "bytes 0-3/4",
        "accept-ranges": "bytes",
    }
    upstream.iter_bytes.return_value = [b"data"]
    stream.__enter__.return_value = upstream
    media_client.stream.return_value = stream

    with patch.object(app_module, "MEDIA_CLIENT", media_client, create=False):
        response = TestClient(app_module.app).get(
            "/api/media",
            params={
                "url": "https://v3-dy-o.douyin.com/video.mp4",
                "filename": "sample.mp4",
            },
            headers={"range": "bytes=0-3", "if-range": '"sample-etag"'},
        )

    assert response.status_code == 206
    assert response.content == b"data"
    media_client.stream.assert_called_once()
    assert media_client.stream.call_args.kwargs["headers"] == {
        "range": "bytes=0-3",
        "if-range": '"sample-etag"',
    }
    stream.__exit__.assert_called_once_with(None, None, None)


def test_noncritical_tutorial_images_are_lazy_loaded() -> None:
    assert HTML.count('loading="lazy"') >= 4


def test_mascot_assets_fit_the_rendered_size_budget() -> None:
    for name in ("mascot-idle.png", "mascot-success.png", "mascot-error.png"):
        asset = STATIC_DIR / "assets" / "b2" / name
        assert asset.stat().st_size <= 450_000, f"{name} is {asset.stat().st_size} bytes"


if __name__ == "__main__":
    test_thread_page_is_fetched_once_for_video_then_image_detection()
    test_media_proxy_reuses_the_process_http_client()
    test_noncritical_tutorial_images_are_lazy_loaded()
    test_mascot_assets_fit_the_rendered_size_budget()
