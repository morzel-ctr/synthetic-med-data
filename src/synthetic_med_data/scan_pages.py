"""Turn generated HTML documents into PNG pages that look like scans.

Pipeline: Chrome headless prints the HTML to a paginated PDF (honoring the
documents' print CSS), poppler's pdftoppm rasterizes each page in grayscale,
and Pillow applies deterministic scan artifacts — a slight per-document
rotation, softened contrast, mild blur, and a paper-texture overlay — before
saving compact palette PNGs. Everything is deterministic: the rotation angle
and the noise texture derive from hashes, not a random generator, so
re-running produces identical bytes.
"""

import argparse
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

BROWSERS = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")
MAX_ANGLE = 0.7  # degrees
NOISE_SEED = b"synthetic-med-data-paper"
PNG_COLORS = 16  # grayscale levels kept after quantization (keeps files small)
DEFAULT_DPI = 120


def find_browser() -> str | None:
    for name in BROWSERS:
        path = shutil.which(name)
        if path:
            return path
    return None


def deterministic_angle(name: str) -> float:
    digest = hashlib.sha256(name.encode()).digest()
    fraction = int.from_bytes(digest[:4], "big") / 2**32
    return (fraction * 2 - 1) * MAX_ANGLE


def noise_tile(size: int = 256) -> Image.Image:
    """Near-white paper texture generated from a hash stream (no RNG)."""
    data = bytearray()
    counter = 0
    while len(data) < size * size:
        data += hashlib.sha256(NOISE_SEED + counter.to_bytes(4, "big")).digest()
        counter += 1
    pixels = bytes(240 + b % 16 for b in data[: size * size])
    return Image.frombytes("L", (size, size), pixels)


def paper_texture(size: tuple[int, int]) -> Image.Image:
    tile = noise_tile()
    texture = Image.new("L", size)
    for x in range(0, size[0], tile.width):
        for y in range(0, size[1], tile.height):
            texture.paste(tile, (x, y))
    # Low-frequency mottling reads as paper just as well as per-pixel noise,
    # but compresses to a fraction of the size in PNG.
    return texture.filter(ImageFilter.GaussianBlur(1.6))


def apply_scan_effects(page: Image.Image, doc_name: str) -> Image.Image:
    img = page.convert("L")
    img = img.rotate(
        deterministic_angle(doc_name),
        resample=Image.Resampling.BICUBIC,
        expand=False,
        fillcolor=255,
    )
    img = ImageEnhance.Contrast(img).enhance(0.9)  # scanners rarely capture true black
    img = img.filter(ImageFilter.GaussianBlur(0.4))
    return ImageChops.multiply(img, paper_texture(img.size))


def page_file_name(stem: str, page: int, total: int) -> str:
    pad = max(2, len(str(total)))
    return f"{stem}_page_{page:0{pad}d}.png"


def stamp_truncation_notice(page: Image.Image, shown: int, total: int) -> Image.Image:
    """Stamp a bordered notice near the bottom of a page (drawn pre-effects,
    so it picks up the same scan artifacts as the rest of the document)."""
    text = f"SCAN LIMITED TO {shown} OF {total} PAGES - REMAINING RESULTS NOT INCLUDED"
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=max(14, page.width // 55))
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    pad = 14
    box_w, box_h = right - left + 2 * pad, bottom - top + 2 * pad
    x = (page.width - box_w) // 2
    y = page.height - box_h - page.height // 18
    draw.rectangle((x, y, x + box_w, y + box_h), fill=255, outline=0, width=3)
    draw.text((x + pad - left, y + pad - top), text, font=font, fill=0)
    return page


def html_to_pdf(html: Path, pdf: Path) -> None:
    browser = find_browser()
    if browser is None:
        msg = f"no Chrome/Chromium binary found (looked for {', '.join(BROWSERS)})"
        raise SystemExit(msg)
    subprocess.run(
        [
            browser,
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf}",
            html.resolve().as_uri(),
        ],
        check=True,
        capture_output=True,
    )


def pdf_page_count(pdf: Path) -> int:
    result = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[-1])
    msg = f"pdfinfo reported no page count for {pdf}"
    raise SystemExit(msg)


def pdf_to_pages(pdf: Path, work_dir: Path, dpi: int, last: int | None = None) -> list[Path]:
    prefix = work_dir / "page"
    command = ["pdftoppm", "-png", "-gray", "-r", str(dpi)]
    if last is not None:
        command += ["-l", str(last)]
    subprocess.run([*command, str(pdf), str(prefix)], check=True, capture_output=True)
    return sorted(work_dir.glob("page-*.png"))


def scan_html(
    html: Path, out_dir: Path, dpi: int = DEFAULT_DPI, max_pages: int | None = None
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = []
    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)
        pdf = work_dir / "doc.pdf"
        html_to_pdf(html, pdf)
        total = pdf_page_count(pdf)
        pages = pdf_to_pages(pdf, work_dir, dpi, last=max_pages)
        for number, page_path in enumerate(pages, start=1):
            with Image.open(page_path) as page:
                sheet = page.convert("L")
            if number == len(pages) and total > len(pages):
                sheet = stamp_truncation_notice(sheet, shown=len(pages), total=total)
            scanned = apply_scan_effects(sheet, html.name)
            output = out_dir / page_file_name(html.stem, number, len(pages))
            scanned.quantize(PNG_COLORS).save(output, optimize=True)
            outputs.append(output)
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path, help="HTML document, or a directory of documents")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        required=True,
        help="directory to write the PNG pages into",
    )
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI, help="rasterization DPI")
    parser.add_argument(
        "--max-pages",
        type=int,
        help="render at most this many pages per document; the last rendered"
        " page is stamped with a truncation notice when pages are omitted",
    )
    args = parser.parse_args()
    paths = sorted(args.html.glob("*.html")) if args.html.is_dir() else [args.html]
    for path in paths:
        for output in scan_html(path, args.output_dir, args.dpi, args.max_pages):
            print(output)


if __name__ == "__main__":
    main()
