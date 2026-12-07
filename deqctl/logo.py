"""Turn any picture into the unit's 320x80 1-bit boot logo (1 = drawn/dark pixel)."""
from __future__ import annotations

from PIL import Image, ImageOps

from .protocol import LOGO_H, LOGO_W


def prepare(img: Image.Image, fit: str = "fit", threshold: int = 128, invert: bool = False,
            dither: bool = False) -> Image.Image:
    """Return a 320x80 mode-'L' image where black (0) means a drawn pixel."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img)
    g = img.convert("L")
    if g.size != (LOGO_W, LOGO_H):
        if fit == "stretch":
            g = g.resize((LOGO_W, LOGO_H), Image.LANCZOS)
        elif fit == "fill":
            g = ImageOps.fit(g, (LOGO_W, LOGO_H), Image.LANCZOS)
        else:
            g = ImageOps.pad(g, (LOGO_W, LOGO_H), Image.LANCZOS, color=255)
    if invert:
        g = ImageOps.invert(g)
    if dither:
        return g.convert("1").convert("L")
    return g.point(lambda v: 255 if v >= threshold else 0)


def image_to_rows(img: Image.Image, **kw) -> list[list[int]]:
    g = prepare(img, **kw)
    px = g.load()
    return [[1 if px[x, y] < 128 else 0 for x in range(LOGO_W)] for y in range(LOGO_H)]


def rows_to_image(rows, scale: int = 1) -> Image.Image:
    img = Image.new("L", (LOGO_W, LOGO_H), 255)
    px = img.load()
    for y in range(LOGO_H):
        for x in range(LOGO_W):
            if rows[y][x]:
                px[x, y] = 0
    if scale > 1:
        img = img.resize((LOGO_W * scale, LOGO_H * scale), Image.NEAREST)
    return img
