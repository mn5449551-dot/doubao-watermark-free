from __future__ import annotations

import html
import json
import re
import urllib.parse
from dataclasses import asdict, dataclass
from collections.abc import Iterable
from pathlib import Path

import httpx

from .decoder import VideoDecoder
from .models import MediaItem, ParseResult


FPLAY_RE = re.compile(r"https://vas-lf-x\.snssdk\.com/video/fplay/1/[^\"'<>\\\s]+")
FPLAY_HOST = "https://vas-lf-x.snssdk.com"
FPLAY_CODEC_TYPES = ("1",)
GET_VIDEO_MODEL_URL = "https://www.doubao.com/alice/resource/get_video_model"
HEADERS = {
    "accept-language": "zh-CN,zh;q=0.9,en;q=0.8",
    "user-agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    ),
}


class VideoParseError(RuntimeError):
    pass


class MissingAuthError(VideoParseError):
    pass


THREAD_SSR_UNAVAILABLE_ERROR_CODE = "DOUBAO_THREAD_SSR_UNAVAILABLE"


@dataclass(frozen=True)
class AuthContext:
    cookie: str | None = None
    headers: dict[str, str] | None = None

    def request_headers(self) -> dict[str, str]:
        headers = dict(HEADERS)
        headers.update(
            {
                "accept": "application/json, text/plain, */*",
                "content-type": "application/json",
                "origin": "https://www.doubao.com",
                "referer": "https://www.doubao.com/",
            }
        )
        if self.headers:
            headers.update(self.headers)
        if self.cookie:
            headers["cookie"] = self.cookie
        return headers


@dataclass(frozen=True)
class VideoAsset:
    source_url: str
    media_url: str
    name: str
    definition: str | None
    codec_type: str | None
    width: int | None
    height: int | None
    size: int | None
    file_id: str | None
    file_hash: str | None
    feature_id: str
    source: str = "clean_fplay"

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_html(text: str) -> str:
    value = text
    for _ in range(5):
        value = html.unescape(value)
        value = value.replace("\\u002F", "/").replace("\\/", "/")
    return value


def extract_fplay_urls(text: str) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for match in FPLAY_RE.findall(normalize_html(text)):
        url = match.strip().rstrip("\\")
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def describe_thread_render_failure(response: httpx.Response) -> str | None:
    render_mode = response.headers.get("x-modernjs-render")
    ssr_fallback = response.headers.get("x-edenx-ssr-fallback")
    if render_mode != "client" and not ssr_fallback:
        return None
    return (
        f"{THREAD_SSR_UNAVAILABLE_ERROR_CODE}: Doubao returned a client-rendered thread shell; "
        f"status={response.status_code}, final_url={response.url}, content_bytes={len(response.content)}, "
        f"x-modernjs-render={render_mode or 'missing'}, "
        f"x-edenx-ssr-fallback={ssr_fallback or 'missing'}"
    )


def build_clean_fplay_url(fplay_url: str, codec_type: str = "1") -> str:
    if fplay_url.startswith("/"):
        fplay_url = urllib.parse.urljoin(FPLAY_HOST, fplay_url)
    parsed = urllib.parse.urlsplit(fplay_url)
    query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
    query.pop("force_fids", None)
    query.pop("logo_type", None)
    query["codec_type"] = codec_type
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), parsed.fragment)
    )


def is_clean_video_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    lr = (query.get("lr") or [""])[0]
    return (
        parsed.scheme in {"http", "https"}
        and "/video/tos/" in parsed.path
        and "watermark" not in url.lower()
        and not lr
    )


def video_score(asset: VideoAsset) -> tuple[int, int]:
    definition = str(asset.definition or "")
    digits = "".join(ch for ch in definition if ch.isdigit())
    rank = int(digits or 0)
    return rank, int(asset.size or 0)


def video_result_score(asset: VideoAsset) -> tuple[int, int, int]:
    quality, size = video_score(asset)
    return quality, size, 0


def parse_thread_video(thread_url: str, decoder: VideoDecoder | None = None) -> VideoAsset:
    candidates = parse_thread_video_candidates(thread_url, decoder=decoder)
    return sorted(candidates, key=video_score, reverse=True)[0]


def parse_thread_video_candidates(thread_url: str, decoder: VideoDecoder | None = None) -> list[VideoAsset]:
    if "doubao.com/thread/" not in thread_url:
        raise VideoParseError("Only doubao.com/thread/ video links are supported by this parser")

    decoder = decoder or VideoDecoder()
    with httpx.Client(timeout=45, headers=HEADERS, follow_redirects=True) as client:
        page = client.get(thread_url)
        page.raise_for_status()
        return parse_thread_video_response_candidates(thread_url, page, client, decoder)


def parse_thread_video_response_candidates(
    thread_url: str,
    response: httpx.Response,
    client: httpx.Client,
    decoder: VideoDecoder | None = None,
) -> list[VideoAsset]:
    decoder = decoder or VideoDecoder()
    fplay_urls = extract_fplay_urls(response.text)
    if not fplay_urls:
        diagnostic = describe_thread_render_failure(response)
        if diagnostic:
            raise VideoParseError(diagnostic)
        raise VideoParseError("No fplay URL found in thread page")
    return _parse_clean_fplay_candidate_list(client, thread_url, fplay_urls, decoder)


def parse_mobile_video_sharing(
    sharing_url: str,
    auth: AuthContext | None = None,
    decoder: VideoDecoder | None = None,
) -> VideoAsset:
    video_id = extract_video_id(sharing_url)
    if not video_id:
        raise VideoParseError("No video_id found in video-sharing URL")
    auth = auth or AuthContext()
    if not auth.cookie and not auth.headers:
        raise MissingAuthError("Mobile video-sharing parsing requires Doubao login cookie")

    decoder = decoder or VideoDecoder()
    with httpx.Client(timeout=45, headers=auth.request_headers(), follow_redirects=True) as client:
        response = client.post(GET_VIDEO_MODEL_URL, json={"params": [{"uri": video_id}]})
        response.raise_for_status()
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise VideoParseError("get_video_model response is not JSON") from exc

        fallback_api = _first_string_by_key(payload, "fallback_api")
        key_seed = _first_string_by_key(payload, "key_seed")
        if not fallback_api:
            raise VideoParseError("get_video_model did not return fallback_api")

        return _parse_clean_fplay_candidates(
            client,
            sharing_url,
            [fallback_api],
            decoder,
            key_seed_hint=key_seed,
        )


def parse_thread_video_result(thread_url: str, decoder: VideoDecoder | None = None) -> ParseResult:
    assets = parse_thread_video_candidates(thread_url, decoder=decoder)
    return video_assets_to_result(assets, entry_type="thread", tested_paths=["thread_html", "fplay", "videodec"])


def parse_thread_video_response_result(
    thread_url: str,
    response: httpx.Response,
    client: httpx.Client,
    decoder: VideoDecoder | None = None,
) -> ParseResult:
    assets = parse_thread_video_response_candidates(thread_url, response, client, decoder)
    return video_assets_to_result(assets, entry_type="thread", tested_paths=["thread_html", "fplay", "videodec"])


def parse_mobile_video_sharing_result(
    sharing_url: str,
    auth: AuthContext | None = None,
    decoder: VideoDecoder | None = None,
) -> ParseResult:
    asset = parse_mobile_video_sharing(sharing_url, auth=auth, decoder=decoder)
    return video_asset_to_result(
        asset,
        entry_type="video_sharing",
        tested_paths=["video_id", "get_video_model", "fplay", "videodec"],
    )


def parse_video_link(
    url: str,
    auth: AuthContext | None = None,
    decoder: VideoDecoder | None = None,
) -> VideoAsset:
    if "doubao.com/video-sharing" in url:
        return parse_mobile_video_sharing(url, auth=auth, decoder=decoder)
    return parse_thread_video(url, decoder=decoder)


def parse_video_link_result(
    url: str,
    auth: AuthContext | None = None,
    decoder: VideoDecoder | None = None,
) -> ParseResult:
    if "doubao.com/video-sharing" in url:
        return parse_mobile_video_sharing_result(url, auth=auth, decoder=decoder)
    return parse_thread_video_result(url, decoder=decoder)


def video_asset_to_result(asset: VideoAsset, entry_type: str, tested_paths: list[str]) -> ParseResult:
    return video_assets_to_result([asset], entry_type=entry_type, tested_paths=tested_paths)


def video_assets_to_result(assets: list[VideoAsset], entry_type: str, tested_paths: list[str]) -> ParseResult:
    sorted_assets = sorted(assets, key=video_result_score, reverse=True)
    recommended_asset = sorted_assets[0] if sorted_assets else None
    items: list[MediaItem] = []
    for asset in sorted_assets:
        codec_type = (asset.codec_type or "").lower()
        if codec_type == "h265":
            playback_note = "当前只返回无水印 clean fplay 候选。若浏览器预览异常,请下载后用本地播放器核验。"
        else:
            playback_note = "当前只返回无水印 clean fplay 候选。浏览器播放能力取决于本机解码支持。"
        items.append(
            MediaItem(
                type="video",
                url=asset.media_url,
                width=asset.width,
                height=asset.height,
                format="mp4",
                codec=asset.codec_type,
                size_bytes=asset.size,
                source=asset.source,
                watermark_status="url_clean",
                is_recommended=asset is recommended_asset,
                metadata={
                    "name": asset.name,
                    "definition": asset.definition,
                    "file_id": asset.file_id,
                    "file_hash": asset.file_hash,
                    "feature_id": asset.feature_id,
                    "playback_note": playback_note,
                },
            )
        )
    if not items:
        raise VideoParseError("No clean video candidate decoded")

    return ParseResult(
        success=True,
        source_url=sorted_assets[0].source_url,
        entry_type=entry_type,
        content_type="video",
        items=items,
        diagnostics={
            "tested_paths": tested_paths,
            "decoder": "ttsdk-ttplayer_standard-1.21.1.9",
        },
    )


def download_video(asset: VideoAsset, output: Path | str) -> Path:
    raw_text = str(output)
    raw_output = Path(output).expanduser()
    output_is_dir = raw_text.endswith(("/", "\\")) or raw_output.is_dir()
    output = raw_output.resolve()
    if output_is_dir:
        output.mkdir(parents=True, exist_ok=True)
        filename = _default_video_filename(asset)
        output = output / filename
    else:
        output.parent.mkdir(parents=True, exist_ok=True)

    with httpx.stream("GET", asset.media_url, headers=HEADERS, timeout=120, follow_redirects=True) as response:
        response.raise_for_status()
        with output.open("wb") as handle:
            for chunk in response.iter_bytes():
                if chunk:
                    handle.write(chunk)
    return output


def _default_video_filename(asset: VideoAsset) -> str:
    stem = asset.file_hash or asset.file_id or asset.name or "doubao_video"
    return f"{stem}.mp4"


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def extract_video_id(sharing_url: str) -> str | None:
    parsed = urllib.parse.urlparse(sharing_url)
    if "doubao.com" not in parsed.netloc or parsed.path != "/video-sharing":
        return None
    return (urllib.parse.parse_qs(parsed.query).get("video_id") or [""])[0] or None


def _parse_clean_fplay_candidates(
    client: httpx.Client,
    source_url: str,
    fplay_urls: Iterable[str],
    decoder: VideoDecoder,
    key_seed_hint: str | None = None,
) -> VideoAsset:
    candidates = _parse_clean_fplay_candidate_list(client, source_url, fplay_urls, decoder, key_seed_hint=key_seed_hint)
    return sorted(candidates, key=video_score, reverse=True)[0]


def _parse_clean_fplay_candidate_list(
    client: httpx.Client,
    source_url: str,
    fplay_urls: Iterable[str],
    decoder: VideoDecoder,
    key_seed_hint: str | None = None,
) -> list[VideoAsset]:
    candidates: list[VideoAsset] = []
    seen: set[tuple[str | None, str | None, str | None, int | None]] = set()
    for fplay_url in fplay_urls:
        for codec_type in FPLAY_CODEC_TYPES:
            clean_fplay_url = build_clean_fplay_url(fplay_url, codec_type=codec_type)
            response = client.get(clean_fplay_url)
            response.raise_for_status()
            try:
                payload = response.json()
            except json.JSONDecodeError as exc:
                raise VideoParseError("fplay response is not JSON") from exc

            data = payload.get("video_info", {}).get("data") or payload.get("data") or payload
            if not isinstance(data, dict):
                continue
            key_seed = (
                data.get("key_seed")
                or key_seed_hint
                or urllib.parse.parse_qs(urllib.parse.urlparse(clean_fplay_url).query).get("key_seed", [""])[0]
            )
            video_list = data.get("video_list") or {}
            if not isinstance(video_list, dict):
                continue

            for name, item in video_list.items():
                if not isinstance(item, dict):
                    continue
                try:
                    decoded_url = decoder.decode_main_url(item.get("main_url") or "", key_seed)
                except Exception:
                    continue
                if not is_clean_video_url(decoded_url):
                    continue
                size = _to_int(item.get("size"))
                dedupe_key = (item.get("file_id"), item.get("file_hash"), item.get("codec_type"), size)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                parsed = urllib.parse.urlparse(decoded_url)
                query = urllib.parse.parse_qs(parsed.query)
                candidates.append(
                    VideoAsset(
                        source_url=source_url,
                        media_url=decoded_url,
                        name=name,
                        definition=item.get("definition"),
                        codec_type=item.get("codec_type"),
                        width=_to_int(item.get("vwidth")),
                        height=_to_int(item.get("vheight")),
                        size=size,
                        file_id=item.get("file_id"),
                        file_hash=item.get("file_hash"),
                        feature_id=(query.get("feature_id") or [""])[0],
                    )
                )

    if not candidates:
        raise VideoParseError("No clean video candidate decoded")
    candidates.sort(key=video_score, reverse=True)
    return candidates


def _first_string_by_key(value, target_key: str) -> str | None:
    if isinstance(value, dict):
        found = value.get(target_key)
        if isinstance(found, str) and found:
            return found
        for child in value.values():
            nested = _first_string_by_key(child, target_key)
            if nested:
                return nested
    elif isinstance(value, list):
        for child in value:
            nested = _first_string_by_key(child, target_key)
            if nested:
                return nested
    return None
