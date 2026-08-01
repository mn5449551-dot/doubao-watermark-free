from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .image import download_images, parse_thread_images
from .parser import ParseFailure, parse_supported_link
from .video import AuthContext, download_video, parse_video_link, parse_video_link_result


def main() -> int:
    parser = argparse.ArgumentParser(prog="doubao-watermark-free")
    subparsers = parser.add_subparsers(dest="command", required=True)

    parse_any = subparsers.add_parser("parse", help="Parse a Doubao link and return downloadable media")
    parse_any.add_argument("url")

    parse_video = subparsers.add_parser("parse-video", help="Parse a Doubao video link")
    parse_video.add_argument("url")
    parse_video.add_argument("--cookie", help="Doubao login cookie; defaults to DOUBAO_COOKIE")

    parse_image = subparsers.add_parser("parse-image", help="Parse a Doubao thread image link")
    parse_image.add_argument("url")

    download = subparsers.add_parser("download-video", help="Download a watermark-free Doubao video")
    download.add_argument("url")
    download.add_argument("-o", "--output", default="downloads/", help="Output file or directory")
    download.add_argument("--cookie", help="Doubao login cookie; defaults to DOUBAO_COOKIE")

    download_image = subparsers.add_parser("download-image", help="Download watermark-free Doubao thread images")
    download_image.add_argument("url")
    download_image.add_argument("-o", "--output", default="downloads", help="Output directory")

    args = parser.parse_args()
    try:
        if args.command == "parse":
            result = parse_supported_link(args.url)
            print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "parse-video":
            result = parse_video_link_result(args.url, auth=_auth_from_args(args))
            print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "parse-image":
            result = parse_thread_images(args.url)
            print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "download-video":
            asset = parse_video_link(args.url, auth=_auth_from_args(args))
            path = download_video(asset, args.output)
            print(json.dumps({"path": str(path), "asset": asset.to_dict()}, ensure_ascii=False, indent=2))
            return 0
        if args.command == "download-image":
            result = parse_thread_images(args.url)
            paths = download_images(result, Path(args.output))
            print(
                json.dumps(
                    {"paths": [str(path) for path in paths], "result": result.to_dict()},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
    except ParseFailure as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))
        return 2
    except Exception as exc:
        print(
            json.dumps(
                {
                    "success": False,
                    "command": args.command,
                    "error_code": exc.__class__.__name__,
                    "message": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    raise AssertionError(args.command)


def _auth_from_args(args) -> AuthContext | None:
    cookie = getattr(args, "cookie", None) or os.environ.get("DOUBAO_COOKIE")
    return AuthContext(cookie=cookie) if cookie else None


if __name__ == "__main__":
    raise SystemExit(main())
