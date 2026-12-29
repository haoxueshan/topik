"""Optional tooling integration test. Run with NumPy, Pillow and PyMuPDF."""
import sys
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scratch import overlay, pages
from page_geometry import pdf_point


def exercise():
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "paper.pdf"
        pages.OCRDIR = tmp
        angles = (0, 90, 180, 270)
        with pymupdf.open() as doc:
            for angle in angles:
                page = doc.new_page(width=320, height=480)
                page.draw_rect((72, 92, 88, 108), fill=(0,0,0))
                page.set_rotation(angle)
            doc.save(pdf)
        for dpi in (96,150,240):
            pages.DPI = dpi
            rows = []
            for index, (path, width, height) in enumerate(pages.render(pdf, Path(tmp) / str(dpi), "paper")):
                with Image.open(path) as image:
                    x, y = pdf_point(80,380,320,480,angles[index],(width,height))
                    assert image.getpixel((x,y)) < 20
                    rows.append(["paper", index, round(1000*y/height), 1])
            test = dict(docs={"paper":{"h":1000}}, q={"R":rows}, level="II")
            preview = overlay.overlay(pdf, test, "paper", 1, 4)
            assert (255,0,0) in [color for count,color in preview.getcolors(10000)]
        assert len(pages.strips(pdf, "test")) == 4
        print("PDF raster, 4 rotations x 3 DPI, OCR strips and preview passed")


if __name__ == "__main__":
    exercise()
