from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .models import MediaItem, ParseResult
from .video import HEADERS, describe_thread_render_failure


class ImageParseError(RuntimeError):
    pass


def parse_thread_images(thread_url: str) -> ParseResult:
    if "doubao.com/thread/" not in thread_url:
        raise ImageParseError("Only doubao.com/thread/ image links are supported by this parser")

    with httpx.Client(timeout=45, headers=HEADERS, follow_redirects=True) as client:
        response = client.get(thread_url)
        response.raise_for_status()

    return parse_thread_images_response(thread_url, response)


def parse_thread_images_response(thread_url: str, response: httpx.Response) -> ParseResult:
    page = response.text

    try:
        json_data = _extract_page_data(page)
    except ImageParseError as exc:
        diagnostic = describe_thread_render_failure(response)
        if diagnostic:
            raise ImageParseError(diagnostic) from exc
        raise
    raw_images = _extract_image_raw_list(json_data)
    if not raw_images:
        raise ImageParseError("No image_ori_raw item found in thread page")

    items = []
    for index, image in enumerate(raw_images, start=1):
        image_url = str(image.get("url") or "").replace("&amp;", "&")
        if not image_url:
            continue
        items.append(
            MediaItem(
                type="image",
                url=image_url,
                width=_to_int(image.get("width")),
                height=_to_int(image.get("height")),
                format=_guess_format(image_url),
                source="image_ori_raw",
                watermark_status="url_clean",
                is_recommended=index == 1,
                metadata={"index": index},
            )
        )

    if not items:
        raise ImageParseError("Image records exist but no usable image URL was found")

    return ParseResult(
        success=True,
        source_url=thread_url,
        entry_type="thread",
        content_type="image",
        items=items,
        diagnostics={"tested_paths": ["thread_html", "image_ori_raw"]},
    )


def download_images(result: ParseResult, output: Path) -> list[Path]:
    output = output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    with httpx.Client(timeout=120, headers=HEADERS, follow_redirects=True) as client:
        for index, item in enumerate(result.items, start=1):
            suffix = item.format or "jpg"
            path = output / f"doubao_image_{index}.{suffix}"
            response = client.get(item.url)
            response.raise_for_status()
            path.write_bytes(response.content)
            paths.append(path)
    return paths


def _extract_page_data(page: str):
    patterns = [
        'data-script-src="modern-run-router-data-fn" data-fn-args="(.*?)" nonce="',
        'data-script-src="modern-run-window-fn" data-fn-name="mergeLoaderData" data-fn-args="(.*?)" nonce="',
    ]
    for pattern in patterns:
        match = re.search(pattern, page, re.DOTALL)
        if match:
            return json.loads(match.group(1).replace("&quot;", '"'))
    raise ImageParseError("Unable to find Doubao page init data")


def _extract_image_raw_list(json_data) -> list[dict]:
    images: list[dict] = []
    for data in json_data:
        if isinstance(data, dict) and data.get("data"):
            message_list = data["data"]["message_snapshot"]["message_list"]
            _collect_images_from_messages(message_list, images)
        elif isinstance(data, list) and data:
            router_data = json.loads(data[0]["routerDataFnArgs"][0])
            message_list = router_data["data"]["message_snapshot"]["message_list"]
            _collect_images_from_messages(message_list, images)
    return images


def _collect_images_from_messages(message_list, images: list[dict]) -> None:
    for message in message_list:
        if not message.get("content_block"):
            continue
        for block in message["content_block"]:
            content = block.get("content_v2") or block.get("content")
            parsed = json.loads(content) if isinstance(content, str) else content
            if not isinstance(parsed, dict) or not parsed.get("creation_block"):
                continue
            for creation in parsed["creation_block"].get("creations") or []:
                image = creation.get("image", {}).get("image_ori_raw")
                if image:
                    images.append(image)


def _guess_format(url: str) -> str | None:
    path = urlparse(url).path.lower()
    for suffix in ("png", "jpg", "jpeg", "webp"):
        if path.endswith(f".{suffix}"):
            return "jpg" if suffix == "jpeg" else suffix
    return None


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
