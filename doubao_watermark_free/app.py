from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .parser import ParseFailure, parse_supported_link
from .video import HEADERS, THREAD_SSR_UNAVAILABLE_ERROR_CODE


STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_MEDIA_HOST_SUFFIXES = (
    ".douyin.com",
    ".byteimg.com",
    ".pstatp.com",
)
PARSE_UPSTREAM_ENV = "DOUBAO_PARSE_UPSTREAM_URL"
PARSE_UPSTREAM_HOP_HEADER = "x-doubao-parse-upstream-hop"
MEDIA_CLIENT = httpx.Client(
    timeout=120,
    follow_redirects=True,
    headers={**HEADERS, "accept": "*/*"},
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    MEDIA_CLIENT.close()

app = FastAPI(
    title="豆包无水印下载",
    version="0.1.0",
    description="内部工具:解析豆包 thread 分享链接并返回无水印资源。",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ParseRequest(BaseModel):
    url: str


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/media")
def media_proxy(request: Request, url: str, filename: str | None = None):
    if not _is_allowed_media_url(url):
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error_code": "UNSUPPORTED_MEDIA_URL",
                "message": "这个媒体地址不在允许的豆包资源域名范围内。",
            },
        )

    request_headers = {}
    for header in ("range", "if-range"):
        if request.headers.get(header):
            request_headers[header] = request.headers[header]

    stream = MEDIA_CLIENT.stream("GET", url, headers=request_headers)
    try:
        upstream = stream.__enter__()
    except Exception:
        raise

    response_headers = {}
    for key in ("content-type", "content-length", "content-range", "accept-ranges"):
        value = upstream.headers.get(key)
        if value:
            response_headers[key] = value
    response_headers["cache-control"] = "no-store"
    if filename:
        response_headers["content-disposition"] = f'attachment; filename="{_safe_filename(filename)}"'

    def body() -> Iterator[bytes]:
        try:
            for chunk in upstream.iter_bytes():
                if chunk:
                    yield chunk
        finally:
            stream.__exit__(None, None, None)

    return StreamingResponse(body(), status_code=upstream.status_code, headers=response_headers)


@app.get("/api/video-poster")
def video_poster(url: str):
    if not _is_allowed_media_url(url):
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error_code": "UNSUPPORTED_MEDIA_URL",
                "message": "这个媒体地址不在允许的豆包资源域名范围内。",
            },
        )

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error_code": "FFMPEG_NOT_AVAILABLE",
                "message": "当前服务器没有安装 ffmpeg,无法生成视频预览图。",
            },
        )

    header_blob = _ffmpeg_header_blob()
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-headers",
        header_blob,
        "-ss",
        "0.5",
        "-i",
        url,
        "-frames:v",
        "1",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "pipe:1",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=20, check=False)
    except subprocess.TimeoutExpired:
        return JSONResponse(
            status_code=504,
            content={
                "success": False,
                "error_code": "POSTER_TIMEOUT",
                "message": "生成视频预览图超时。",
            },
        )

    if result.returncode != 0 or not result.stdout:
        return JSONResponse(
            status_code=502,
            content={
                "success": False,
                "error_code": "POSTER_GENERATION_FAILED",
                "message": "没有生成视频预览图,请直接下载视频核验。",
                "details": {"stderr": result.stderr.decode("utf-8", errors="replace")[-500:]},
            },
        )

    return Response(
        content=result.stdout,
        media_type="image/jpeg",
        headers={"cache-control": "no-store"},
    )


@app.post("/api/parse")
def parse_link(payload: ParseRequest, request: Request):
    upstream_url = os.environ.get(PARSE_UPSTREAM_ENV, "").strip()
    if upstream_url and not request.headers.get(PARSE_UPSTREAM_HOP_HEADER):
        if not _is_http_url(upstream_url):
            return JSONResponse(
                status_code=500,
                content={
                    "success": False,
                    "error_code": "INVALID_PARSE_UPSTREAM_URL",
                    "message": f"{PARSE_UPSTREAM_ENV} 必须是完整的 HTTP(S) /api/parse 地址。",
                    "tested_paths": ["parse_upstream_config"],
                    "next_check": f"检查服务进程的 {PARSE_UPSTREAM_ENV} 配置。",
                    "details": {},
                },
            )
        return _parse_via_upstream(upstream_url, payload)

    try:
        result = parse_supported_link(payload.url)
        return result.to_dict()
    except ParseFailure as exc:
        if _is_thread_ssr_unavailable(exc):
            return JSONResponse(
                status_code=502,
                content={
                    "success": False,
                    "error_code": THREAD_SSR_UNAVAILABLE_ERROR_CODE,
                    "message": "豆包按当前网络出口返回了不含媒体数据的客户端页面,本地 HTML 解析无法继续。",
                    "tested_paths": [*exc.tested_paths, "thread_response_render_mode"],
                    "next_check": (
                        f"本地开发可设置 {PARSE_UPSTREAM_ENV} 指向可解析的国内部署 /api/parse 地址,"
                        "或让 doubao.com 走国内出口后重试。"
                    ),
                    "details": exc.details,
                },
            )
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error_code": exc.__class__.__name__,
                "message": "解析过程异常,请保留链接和错误信息继续排查。",
                "tested_paths": ["api_parse"],
                "next_check": "查看服务端日志,确认是否是豆包页面结构或解码器变化。",
                "details": {"error": str(exc)},
            },
        )


def _parse_via_upstream(upstream_url: str, payload: ParseRequest) -> JSONResponse:
    try:
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            response = client.post(
                upstream_url,
                json={"url": payload.url},
                headers={PARSE_UPSTREAM_HOP_HEADER: "1"},
            )
    except httpx.HTTPError as exc:
        return JSONResponse(
            status_code=502,
            content={
                "success": False,
                "error_code": "PARSE_UPSTREAM_UNAVAILABLE",
                "message": "配置的解析上游当前不可用。",
                "tested_paths": ["parse_upstream"],
                "next_check": f"检查 {PARSE_UPSTREAM_ENV} 指向的服务健康状态。",
                "details": {"error": str(exc)},
            },
        )

    try:
        content = response.json()
    except ValueError:
        content = None
    if not isinstance(content, dict):
        return JSONResponse(
            status_code=502,
            content={
                "success": False,
                "error_code": "INVALID_PARSE_UPSTREAM_RESPONSE",
                "message": "解析上游没有返回符合接口约定的 JSON 对象。",
                "tested_paths": ["parse_upstream"],
                "next_check": f"确认 {PARSE_UPSTREAM_ENV} 指向 /api/parse 接口。",
                "details": {"upstream_status": response.status_code},
            },
        )
    return JSONResponse(status_code=response.status_code, content=content)


def _is_thread_ssr_unavailable(exc: ParseFailure) -> bool:
    return any(THREAD_SSR_UNAVAILABLE_ERROR_CODE in str(value) for value in exc.details.values())


def _is_http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_allowed_media_url(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    return (
        parsed.scheme == "https"
        and bool(host)
        and any(host.endswith(suffix) for suffix in ALLOWED_MEDIA_HOST_SUFFIXES)
    )


def _safe_filename(filename: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    return (cleaned or "doubao_media")[:120]


def _ffmpeg_header_blob() -> str:
    headers = {
        "user-agent": HEADERS["user-agent"],
        "accept-language": HEADERS["accept-language"],
        "accept": "*/*",
    }
    return "".join(f"{key}: {value}\r\n" for key, value in headers.items())
