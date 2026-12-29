"""python scratch/overlay.py 64-I paper 5 14 [staging_dir]"""
import json
import sys
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from page_geometry import scale


def overlay(pdf, test, doc, first, last):
    # Draw on the upright raster. PDF CropBox offsets and rotation are applied
    # exactly once by get_pixmap, including when page sizes vary within a test.
    ref = test["docs"][doc]["h"]
    tiles = []
    with pymupdf.open(pdf) as pages:
        if not 1 <= first <= last <= len(pages):
            raise ValueError("页码超出范围")
        for page in range(first - 1, last):
            pix = pages[page].get_pixmap(dpi=54, colorspace=pymupdf.csRGB)
            tile = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            draw = ImageDraw.Draw(tile)
            for part, rows in test["q"].items():
                start = 51 if part == "W" else 31 if part == "R" and test["level"] == "I" else 1
                for number, (name, p, y, exact) in enumerate(rows, start):
                    if name != doc or p != page:
                        continue
                    pos = round(scale(y, ref, tile.height))
                    draw.rectangle((0, pos, 28, pos + 12), fill="red" if exact else "orange")
                    draw.text((2, pos), str(number), fill="white")
            tiles.append(tile)
    width = max(t.width for t in tiles) + 4
    height = max(t.height for t in tiles) + 4
    result = Image.new("RGB", (width * min(5, len(tiles)), height * ((len(tiles)+4)//5)), "white")
    for i, tile in enumerate(tiles):
        result.paste(tile, (i % 5 * width, i // 5 * height))
    return result


if __name__ == "__main__":
    tid, doc, first, last = sys.argv[1:5]
    directory = Path(sys.argv[5]) if len(sys.argv)>5 else ROOT / "app/data"
    text = (directory / "tests.js").read_text(encoding="utf-8")
    test = json.loads(text[text.index("{"):text.rindex("}")+1])[tid]
    pdf = ROOT / "papers" / str(test["n"]) / test["level"] / (doc + ".pdf")
    target = Path(tempfile.mkdtemp(prefix="topik-overlay-")) / "preview.png"
    overlay(pdf, test, doc, int(first), int(last)).save(target)
    print(target)
