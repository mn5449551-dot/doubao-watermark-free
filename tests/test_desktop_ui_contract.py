from __future__ import annotations

import re
from pathlib import Path


CSS_PATH = (
    Path(__file__).resolve().parents[1]
    / "doubao_watermark_free"
    / "static"
    / "styles.css"
)
CSS = CSS_PATH.read_text(encoding="utf-8")
STATIC_DIR = CSS_PATH.parent
HTML = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
SCRIPT = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
DESKTOP_QUERY = "@media (min-width: 901px)"


def _balanced_block(source: str, marker: str) -> str:
    marker_start = source.index(marker)
    block_start = source.index("{", marker_start)
    depth = 1
    for index in range(block_start + 1, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[block_start + 1 : index]
    raise AssertionError(f"Unclosed CSS block after {marker!r}")


GLOBAL_CSS = CSS[: CSS.index(DESKTOP_QUERY)]
DESKTOP_CSS = _balanced_block(CSS, DESKTOP_QUERY)


def _normalized(value: str) -> str:
    return " ".join(value.split())


def _declarations(source: str, selector: str) -> dict[str, str]:
    expected = _normalized(selector)
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", source, re.DOTALL):
        if _normalized(match.group(1)) != expected:
            continue
        declarations: dict[str, str] = {}
        for item in match.group(2).split(";"):
            name, separator, value = item.partition(":")
            if separator:
                declarations[name.strip()] = value.strip()
        return declarations
    raise AssertionError(f"Missing CSS rule for {selector!r}")


def _optional_declarations(source: str, selector: str) -> dict[str, str]:
    try:
        return _declarations(source, selector)
    except AssertionError:
        return {}


def _cascaded(selector: str) -> dict[str, str]:
    declarations = _declarations(GLOBAL_CSS, selector).copy()
    declarations.update(_optional_declarations(DESKTOP_CSS, selector))
    return declarations


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.removeprefix("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))


def _luminance(color: tuple[int, int, int]) -> float:
    channels = []
    for channel in color:
        value = channel / 255
        channels.append(
            value / 12.92
            if value <= 0.04045
            else ((value + 0.055) / 1.055) ** 2.4
        )
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _hex_value(value: str) -> str:
    match = re.fullmatch(r"#[0-9a-fA-F]{6}", value.strip())
    assert match, f"Expected an opaque six-digit hex color, got {value!r}"
    return match.group(0)


def _background_colors(value: str) -> list[tuple[int, int, int]]:
    root = _declarations(GLOBAL_CSS, ":root")
    colors: list[tuple[int, int, int]] = []
    for match in re.finditer(r"#[0-9a-fA-F]{6}|var\((--[\w-]+)\)", value):
        token = match.group(0)
        if token.startswith("var("):
            token = _hex_value(root[match.group(1)])
        colors.append(_rgb(token))
    assert colors, f"No testable colors found in {value!r}"
    return colors


def _textarea_backgrounds() -> list[tuple[int, int, int]]:
    value = _declarations(GLOBAL_CSS, "textarea")["background"]
    match = re.fullmatch(
        r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)",
        value,
    )
    assert match, f"Expected an rgba textarea background, got {value!r}"
    foreground = tuple(int(match.group(index)) for index in (1, 2, 3))
    alpha = float(match.group(4))
    underlay = _rgb(_hex_value(_declarations(GLOBAL_CSS, ":root")["--bg"]))
    composited = tuple(
        round(foreground[index] * alpha + underlay[index] * (1 - alpha))
        for index in range(3)
    )
    return [foreground, composited]


def test_desktop_stage_keeps_a_height_constrained_16_by_9_frame() -> None:
    page = _declarations(DESKTOP_CSS, "html, body")
    shell = _declarations(DESKTOP_CSS, ".app-shell")
    result_band = _declarations(DESKTOP_CSS, ".result-band")
    result_shell = _declarations(DESKTOP_CSS, ".result-shell")
    card = _declarations(DESKTOP_CSS, ".resource-card")
    preview = _declarations(DESKTOP_CSS, ".resource-preview")
    stage = _declarations(DESKTOP_CSS, ".video-stage")

    assert page["overflow"] == "hidden"
    assert shell["height"] == "100dvh"
    assert result_band["align-self"] == "start"
    assert result_band["height"] == "auto"
    assert result_shell["height"] == "auto"
    assert card["height"] == "auto"
    assert preview.get("display") == "grid"
    assert preview.get("height") == "auto"
    assert stage.get("aspect-ratio") == "16 / 9", "desktop stage must be 16:9"
    assert stage.get("height") == "auto"
    assert stage.get("width") == "min(100%, calc(177.7778dvh - 568.889px))"


def test_desktop_mascot_is_viewport_anchored_inside_the_right_edge() -> None:
    mascot = _declarations(DESKTOP_CSS, ".mascot-companion")

    assert mascot["position"] == "fixed"
    assert all(float(value) >= 0 for value in re.findall(r"-?[\d.]+(?=px)", mascot["right"]))
    width_limits = [float(value) for value in re.findall(r"[\d.]+(?=px)", mascot["width"])]
    assert width_limits and max(width_limits) <= 300


def test_desktop_idle_art_has_a_magnifier_and_play_cue() -> None:
    art = _declarations(DESKTOP_CSS, ".stage-idle .stage-art")
    play = _declarations(DESKTOP_CSS, ".stage-idle .stage-art::before")
    handle = _declarations(DESKTOP_CSS, ".stage-idle .stage-art::after")

    assert art["position"] == "relative"
    assert art["border-radius"] == "50%"
    assert play["content"] == '""'
    assert "border-left" in play
    assert handle["content"] == '""'
    assert "rotate(45deg)" in handle["transform"]


def test_desktop_primary_and_placeholder_text_meet_wcag_aa() -> None:
    for selector in (
        ".primary, .download-link",
        ".primary:hover:not(:disabled), .download-link:hover",
    ):
        declarations = _cascaded(selector)
        foreground = _rgb(_hex_value(declarations["color"]))
        ratios = [
            _contrast(foreground, background)
            for background in _background_colors(declarations["background"])
        ]
        assert min(ratios) >= 4.5, f"{selector} contrast ratios: {ratios}"

    placeholder = _cascaded("textarea::placeholder")
    foreground = _rgb(_hex_value(placeholder["color"]))
    ratios = [
        _contrast(foreground, background) for background in _textarea_backgrounds()
    ]
    assert min(ratios) >= 4.5, f"placeholder contrast ratios: {ratios}"
    assert placeholder.get("opacity") == "1"


def test_desktop_result_keeps_the_approved_framed_panel() -> None:
    shell = _declarations(DESKTOP_CSS, ".result-shell")
    head = _declarations(DESKTOP_CSS, ".result-head")
    card = _declarations(DESKTOP_CSS, ".resource-card")

    assert shell["border"] == "1px solid var(--line)"
    assert shell["background"] == "var(--paper)"
    assert shell["box-shadow"] != "none"
    assert shell["backdrop-filter"] == "blur(12px) saturate(112%)"
    assert head["border-bottom"] == "1px solid var(--line)"
    assert card["padding-left"] == "32px"
    assert card["padding-right"] == "32px"


def test_result_supports_multiple_resources_without_stacking_stages() -> None:
    assert 'id="resourceSwitcher"' in HTML
    assert "let currentItems = []" in SCRIPT
    assert "function renderResourceSwitcher" in SCRIPT
    assert "function selectResource" in SCRIPT
    assert "data-resource-index" in SCRIPT
    assert "const item = items[0]" not in SCRIPT


def test_downloads_use_same_origin_proxy_and_open_actions_use_a_new_window() -> None:
    assert 'id="openLink"' in HTML
    assert 'target="_blank"' in HTML
    assert 'rel="noreferrer"' in HTML
    assert 'item.type !== "video" && !filename' in SCRIPT
    assert "return `/api/media?${params.toString()}`" in SCRIPT


if __name__ == "__main__":
    test_desktop_stage_keeps_a_height_constrained_16_by_9_frame()
    test_desktop_mascot_is_viewport_anchored_inside_the_right_edge()
    test_desktop_idle_art_has_a_magnifier_and_play_cue()
    test_desktop_primary_and_placeholder_text_meet_wcag_aa()
    test_desktop_result_keeps_the_approved_framed_panel()
    test_result_supports_multiple_resources_without_stacking_stages()
    test_downloads_use_same_origin_proxy_and_open_actions_use_a_new_window()
