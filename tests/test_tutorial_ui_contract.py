from __future__ import annotations

from pathlib import Path


STATIC_DIR = (
    Path(__file__).resolve().parents[1]
    / "doubao_watermark_free"
    / "static"
)
HTML = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
SCRIPT = (STATIC_DIR / "app.js").read_text(encoding="utf-8")


def test_page_exposes_an_accessible_tutorial_dialog() -> None:
    assert 'id="tutorialButton"' in HTML
    assert 'aria-haspopup="dialog"' in HTML
    assert '<dialog' in HTML and 'id="tutorialDialog"' in HTML
    assert 'aria-labelledby="tutorialTitle"' in HTML
    assert 'id="tutorialCloseButton"' in HTML


def test_tutorial_contains_four_stable_steps_and_four_real_images() -> None:
    for step in range(1, 5):
        assert f'data-tutorial-step="{step}"' in HTML

    expected_assets = (
        "step-1-open-share.webp",
        "step-2-copy-link.webp",
        "step-3-parse-link.webp",
        "step-4-confirm-download.jpg",
    )
    for asset in expected_assets:
        assert f'/static/assets/tutorial/{asset}' in HTML
        assert (STATIC_DIR / "assets" / "tutorial" / asset).is_file()

    assert 'data-tutorial-placeholder="success"' not in HTML


def test_tutorial_script_supports_open_close_and_step_navigation() -> None:
    required_hooks = (
        'document.getElementById("tutorialButton")',
        'document.getElementById("tutorialDialog")',
        'document.getElementById("tutorialCloseButton")',
        'document.getElementById("tutorialPreviousButton")',
        'document.getElementById("tutorialNextButton")',
        "showModal()",
        "tutorialDialog.close()",
        "renderTutorialStep",
    )
    for hook in required_hooks:
        assert hook in SCRIPT


def test_tutorial_tabs_support_standard_arrow_key_navigation() -> None:
    for key in ("ArrowLeft", "ArrowRight", "Home", "End"):
        assert key in SCRIPT
    assert 'tab.addEventListener("keydown"' in SCRIPT
    assert ".focus()" in SCRIPT


if __name__ == "__main__":
    test_page_exposes_an_accessible_tutorial_dialog()
    test_tutorial_contains_four_stable_steps_and_four_real_images()
    test_tutorial_script_supports_open_close_and_step_navigation()
    test_tutorial_tabs_support_standard_arrow_key_navigation()
