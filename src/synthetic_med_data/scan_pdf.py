"""Combine scan-look PNG pages into one PDF per document.

Groups `<doc>_page_NN.png` files by document and assembles them with
Pillow's native multi-page PDF writer (Pillow is MIT-CMU licensed, safe for
commercial closed-source use; img2pdf was deliberately avoided as LGPL).
The PDF creation/modification dates are pinned to a constant so output is
byte-deterministic across runs; page size follows the scan DPI.
"""

import argparse
import re
import time
from pathlib import Path

from PIL import Image

from synthetic_med_data.scan_pages import DEFAULT_DPI

PAGE_PNG = re.compile(r"^(?P<doc>.+)_page_\d+\.png$")

# Fixed timestamp (the batch reference date) keeps PDF bytes reproducible;
# Pillow's PDF writer expects a time.struct_time.
PDF_DATE = time.strptime("2026-07-13T00:00:00", "%Y-%m-%dT%H:%M:%S")


def group_pages(png_dir: Path) -> dict[str, list[Path]]:
    groups: dict[str, list[Path]] = {}
    for path in sorted(png_dir.glob("*.png")):
        match = PAGE_PNG.match(path.name)
        if match:
            groups.setdefault(match.group("doc"), []).append(path)
    return groups


def pages_to_pdf(
    pages: list[Path], output: Path, dpi: int = DEFAULT_DPI, quality: int | None = None
) -> None:
    # Grayscale "L" pages embed as JPEG streams (DCTDecode) — like real scanner
    # PDFs and an order of magnitude smaller than Pillow's raw-flate palette path.
    images = [Image.open(p).convert("L") for p in pages]
    encoder_options = {"quality": quality} if quality is not None else {}
    try:
        images[0].save(
            output,
            format="PDF",
            save_all=True,
            append_images=images[1:],
            resolution=float(dpi),
            title=output.stem,
            creationDate=PDF_DATE,
            modDate=PDF_DATE,
            **encoder_options,
        )
    finally:
        for image in images:
            image.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png_dir", type=Path, help="directory of <doc>_page_NN.png scan pages")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        required=True,
        help="directory to write one PDF per document into",
    )
    parser.add_argument(
        "--dpi", type=int, default=DEFAULT_DPI, help="DPI the pages were rasterized at"
    )
    parser.add_argument(
        "--quality",
        type=int,
        help="JPEG quality for the embedded page streams (Pillow default when omitted)",
    )
    args = parser.parse_args()
    groups = group_pages(args.png_dir)
    if not groups:
        msg = f"no *_page_NN.png files found in {args.png_dir}"
        raise SystemExit(msg)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for doc, pages in sorted(groups.items()):
        output = args.output_dir / f"{doc}.pdf"
        pages_to_pdf(pages, output, args.dpi, args.quality)
        print(output)


if __name__ == "__main__":
    main()
