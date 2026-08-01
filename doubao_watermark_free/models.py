from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class MediaItem:
    type: str
    url: str
    width: int | None = None
    height: int | None = None
    format: str | None = None
    codec: str | None = None
    size_bytes: int | None = None
    source: str | None = None
    watermark_status: str = "url_clean"
    is_recommended: bool = False
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ParseResult:
    success: bool
    source_url: str
    entry_type: str
    content_type: str
    items: list[MediaItem]
    diagnostics: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["items"] = [item.to_dict() for item in self.items]
        return data
