from pathlib import Path

from PIL import Image

from synthetic_med_data.scan_pdf import group_pages, pages_to_pdf


def make_page(path: Path, shade: int) -> None:
    image = Image.new("L", (850, 1100), shade)
    for x in range(0, 850, 7):  # texture so JPEG quality affects size
        for y in range(0, 1100, 5):
            image.putpixel((x, y), (shade + x + y) % 256)
    image.quantize(16).save(path, optimize=True)


def make_scan_dir(tmp_path: Path) -> Path:
    png_dir = tmp_path / "png"
    png_dir.mkdir()
    make_page(png_dir / "Ana_Lopez_lab_type_01_page_01.png", 250)
    make_page(png_dir / "Ana_Lopez_lab_type_01_page_02.png", 240)
    make_page(png_dir / "Bo_Smith_lab_type_01_page_01.png", 245)
    (png_dir / "notes.txt").write_text("not a page")
    return png_dir


def test_group_pages_by_document_in_page_order(tmp_path: Path) -> None:
    groups = group_pages(make_scan_dir(tmp_path))
    assert sorted(groups) == ["Ana_Lopez_lab_type_01", "Bo_Smith_lab_type_01"]
    assert [p.name for p in groups["Ana_Lopez_lab_type_01"]] == [
        "Ana_Lopez_lab_type_01_page_01.png",
        "Ana_Lopez_lab_type_01_page_02.png",
    ]


def test_pages_to_pdf_writes_one_pdf_page_per_image(tmp_path: Path) -> None:
    groups = group_pages(make_scan_dir(tmp_path))
    pdf = tmp_path / "ana.pdf"
    pages_to_pdf(groups["Ana_Lopez_lab_type_01"], pdf)
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF")
    assert data.count(b"/Type /Page\n") == 2


def test_pages_to_pdf_honors_jpeg_quality(tmp_path: Path) -> None:
    groups = group_pages(make_scan_dir(tmp_path))
    default, lower = tmp_path / "q_default.pdf", tmp_path / "q_low.pdf"
    pages_to_pdf(groups["Bo_Smith_lab_type_01"], default)
    pages_to_pdf(groups["Bo_Smith_lab_type_01"], lower, quality=40)
    assert lower.stat().st_size < default.stat().st_size


def test_pdf_output_is_deterministic(tmp_path: Path) -> None:
    groups = group_pages(make_scan_dir(tmp_path))
    (tmp_path / "run1").mkdir()
    (tmp_path / "run2").mkdir()
    first, second = tmp_path / "run1" / "bo.pdf", tmp_path / "run2" / "bo.pdf"
    pages_to_pdf(groups["Bo_Smith_lab_type_01"], first)
    pages_to_pdf(groups["Bo_Smith_lab_type_01"], second)
    assert first.read_bytes() == second.read_bytes()
