from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from .image import parse_thread_images_response
from .video import HEADERS, parse_thread_video_response_result


URL_RE = re.compile(r"https?://[^\s\"'<>]+")
TRAILING_PUNCTUATION = ".,;:!?)]}，。；：！？）】"


@dataclass(frozen=True)
class ParseFailure(Exception):
    error_code: str
    message: str
    tested_paths: list[str] = field(default_factory=list)
    next_check: str | None = None
    status_code: int = 400
    details: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message

    def to_dict(self) -> dict:
        return {
            "success": False,
            "error_code": self.error_code,
            "message": self.message,
            "tested_paths": self.tested_paths,
            "next_check": self.next_check,
            "details": self.details,
        }


def extract_first_url(text: str) -> str:
    match = URL_RE.search(text or "")
    if not match:
        return ""
    return match.group(0).rstrip(TRAILING_PUNCTUATION)


def is_doubao_host(host: str) -> bool:
    return host == "doubao.com" or host.endswith(".doubao.com")


def parse_supported_link(text: str):
    url = extract_first_url(text)
    if not url:
        raise ParseFailure(
            error_code="NO_URL_FOUND",
            message="没有找到有效链接,请粘贴完整的豆包分享链接。",
            tested_paths=["input_text"],
            next_check="确认粘贴内容里包含 https://www.doubao.com/thread/... 链接。",
        )

    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path
    if not is_doubao_host(host):
        raise ParseFailure(
            error_code="UNSUPPORTED_LINK",
            message="当前只支持豆包链接。",
            tested_paths=["input_type_detection"],
            next_check="请粘贴 PC 端豆包 thread 分享链接。",
            details={"url": url},
        )

    if path == "/video-sharing":
        raise ParseFailure(
            error_code="UNSUPPORTED_VIDEO_SHARING",
            message="一期暂不支持手机 video-sharing 视频分享链接。",
            tested_paths=["input_type_detection"],
            next_check="请在 PC 端豆包打开对应内容后,复制 /thread/ 分享链接再解析。",
            details={"url": url},
        )

    if path.startswith("/chat/"):
        raise ParseFailure(
            error_code="UNSUPPORTED_CHAT_LINK",
            message="一期暂不支持登录后的 chat 会话链接。",
            tested_paths=["input_type_detection"],
            next_check="请使用 PC 端分享出来的 /thread/ 链接。",
            details={"url": url},
        )

    if "/thread/" not in path:
        raise ParseFailure(
            error_code="UNSUPPORTED_DOUBAO_LINK",
            message="这个豆包链接类型暂不支持。",
            tested_paths=["input_type_detection"],
            next_check="一期只支持 https://www.doubao.com/thread/... 链接。",
            details={"url": url},
        )

    with httpx.Client(timeout=45, headers=HEADERS, follow_redirects=True) as client:
        response = client.get(url)
        response.raise_for_status()

        video_error: Exception | None = None
        try:
            return parse_thread_video_response_result(url, response, client)
        except Exception as exc:
            video_error = exc

        try:
            return parse_thread_images_response(url, response)
        except Exception as image_error:
            raise ParseFailure(
                error_code="NO_SUPPORTED_MEDIA_FOUND",
                message="没有在这个 thread 链接里找到可下载的无水印图片或视频。",
                tested_paths=["thread_video_fplay", "thread_image_ori_raw"],
                next_check="确认链接来自豆包生成图片或视频结果,或补充这个样本继续排查。",
                details={
                    "url": url,
                    "video_error": str(video_error) if video_error else "",
                    "image_error": str(image_error),
                },
                status_code=422,
            ) from image_error
