import shutil
from pathlib import Path

import pytest
from PIL import Image

from synthetic_med_data.scan_pages import (
    apply_scan_effects,
    deterministic_angle,
    find_browser,
    noise_tile,
    page_file_name,
    scan_html,
    stamp_truncation_notice,
)


def gray_extrema(img: Image.Image) -> tuple[int, int]:
    lo, hi = img.getextrema()
    assert isinstance(lo, int)
    assert isinstance(hi, int)
    return lo, hi


def checkerboard(size: int = 200) -> Image.Image:
    img = Image.new("L", (size, size), 255)
    for x in range(0, size, 20):
        for y in range(0, size, 20):
            if (x + y) % 40 == 0:
                img.paste(0, (x, y, x + 10, y + 10))
    return img


def test_deterministic_angle_is_stable_and_bounded() -> None:
    a = deterministic_angle("Amalia_report_type_01.html")
    assert a == deterministic_angle("Amalia_report_type_01.html")
    assert -0.8 <= a <= 0.8
    assert a != deterministic_angle("Werner_report_type_01.html")


def test_noise_tile_is_deterministic_and_near_white() -> None:
    t1, t2 = noise_tile(), noise_tile()
    assert t1.tobytes() == t2.tobytes()
    lo, hi = gray_extrema(t1)
    assert 235 <= lo <= hi <= 255


def test_scan_effects_are_deterministic_and_preserve_size() -> None:
    out1 = apply_scan_effects(checkerboard(), "doc.html")
    out2 = apply_scan_effects(checkerboard(), "doc.html")
    assert out1.tobytes() == out2.tobytes()
    assert out1.size == (200, 200)
    assert out1.mode == "L"


def test_scan_effects_produce_off_white_paper() -> None:
    blank = Image.new("L", (100, 100), 255)
    out = apply_scan_effects(blank, "doc.html")
    lo, hi = gray_extrema(out)
    assert hi < 256
    assert lo > 200  # blank page stays paper-like, just not pure white


def test_page_file_name_pads_by_total() -> None:
    assert page_file_name("Ana_note_type_01", 1, 9) == "Ana_note_type_01_page_01.png"
    assert page_file_name("Ana_note_type_01", 12, 120) == "Ana_note_type_01_page_012.png"


def test_truncation_notice_is_stamped_and_deterministic() -> None:
    page = Image.new("L", (800, 1000), 255)
    stamped1 = stamp_truncation_notice(page.copy(), shown=3, total=12)
    stamped2 = stamp_truncation_notice(page.copy(), shown=3, total=12)
    assert stamped1.tobytes() == stamped2.tobytes()
    assert stamped1.tobytes() != page.tobytes()  # something was drawn
    lo, _ = gray_extrema(stamped1.crop((0, 800, 800, 1000)))
    assert lo == 0  # dark stamp ink lands in the bottom region


@pytest.mark.skipif(
    find_browser() is None or shutil.which("pdftoppm") is None,
    reason="needs a Chrome/Chromium binary and poppler-utils",
)
def test_scan_html_respects_max_pages(tmp_path: Path) -> None:
    blocks = '<div style="page-break-after: always;">page</div>' * 5
    html = tmp_path / "long_lab_type_01.html"
    html.write_text(f"<!DOCTYPE html><html><body>{blocks}</body></html>")
    out_dir = tmp_path / "png"
    pages = scan_html(html, out_dir, dpi=100, max_pages=2)
    assert [p.name for p in pages] == [
        "long_lab_type_01_page_01.png",
        "long_lab_type_01_page_02.png",
    ]


@pytest.mark.skipif(
    find_browser() is None or shutil.which("pdftoppm") is None,
    reason="needs a Chrome/Chromium binary and poppler-utils",
)
def test_scan_html_end_to_end(tmp_path: Path) -> None:
    html = tmp_path / "mini_note_type_01.html"
    html.write_text("<!DOCTYPE html><html><body><h1>SYNTHETIC</h1><p>hello</p></body></html>")
    out_dir = tmp_path / "png"
    pages = scan_html(html, out_dir, dpi=100)
    assert pages == [out_dir / "mini_note_type_01_page_01.png"]
    assert pages[0].exists()
    img = Image.open(pages[0])
    assert img.width > 500  # letter width at 100 dpi minus nothing: ~850
