"""Photos / scans of a statement page → PNG for the vision model. Pillow is imported on first use, not at import.

Input quality: a frame's effective resolution is its long side over an A4 page's (11.69 in). Below
``LOW_DPI`` the model misreads glyphs and columns (measured: 68 dpi photos shift a column, 150 dpi scans read
"CIRKLE" as "CIRCLE"), so such frames are upscaled with Lanczos to the OCR target before the model call. A
Pillow-only sharpness score (fine over coarse detail) flags blurred input.

``MAX_PIXELS`` guards against decompression bombs. A photo's DPI-equivalent is its long side over
``A4_LONG_IN``. For qwen3.5, a 16 px patch with a 2x2 merge gives 32 px per visual token per side.
``PROMPT_TOKENS`` is the measured size of the extraction prompt and schema. ``OUTPUT_RESERVE_TOKENS`` is the
room kept for the reply: a page of rows is about 2.5k tokens. ``DESKEW_MAX_DEG`` is the search range of the
tilt. A tilt below ``DESKEW_MIN_DEG`` is left alone, so pages without one stay byte-identical. The page
rotates only from that tilt: straight corpus scans estimate 0.3, and turning a 150 dpi scan by it made the
model read CIRCLE for CIRKLE (measured). A 0.5 degree tilt drifts 15 px across a 1700 px row, which is under a
text line. The tilt search runs on a copy of 800 px. The sharpness score uses about 100 dpi A4, so it does not
depend on the scan resolution. The zoomed reading cuts a page into ``BANDS`` horizontal bands, and each band
is enlarged to the pixel budget. ``BAND_OVERLAP`` is the share of the page height that two neighbouring bands
both hold. ``ZOOM`` is the glyph size of the zoomed reading over the normal read: a page that reaches it whole
is one band. A band edge moves up to ``_CUT_WINDOW`` of the page height to the emptiest pixel row. HEIC
support is optional: ``pip install 'ocr-reader[heic]'``. ``dpi`` is the effective resolution of the source
frame (DPI-equivalent on A4). ``sharpness`` is None when not measured. ``upscaled_to`` is the long side after
a Lanczos upscale, and 0 means not upscaled. ``skew_deg`` is the tilt removed before the upscale, and 0 means
the page was level. ``contrast`` is paper minus ink grey level, and None means not measured or blank.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from domain.gates import LOW_DPI

if TYPE_CHECKING:
    from PIL import Image as PILImage

MAX_PIXELS = 40_000_000
A4_LONG_IN = 11.69
PX_PER_TOKEN = 32 * 32
PROMPT_TOKENS = 812
OUTPUT_RESERVE_TOKENS = 2800
DESKEW_MAX_DEG = 5.0
DESKEW_MIN_DEG = 0.3
DESKEW_ROTATE_DEG = 0.5
_DESKEW_SIDE = 800
_SHARPNESS_SIDE = 1170
BANDS = 2
BAND_OVERLAP = 0.08
ZOOM = 2.0
_CUT_WINDOW = 0.04


@cache
def register_heif() -> None:
    """Let Pillow open HEIC photos when the optional extra is installed; call before any ``Image.open``."""
    try:
        from pillow_heif import register_heif_opener  # type: ignore

        register_heif_opener()
    except ImportError:  # pragma: no cover
        pass


@dataclass(frozen=True)
class Frame:
    png: bytes
    dpi: float
    sharpness: float | None
    upscaled_to: int = 0
    skew_deg: float = 0.0
    contrast: float | None = None


def pixel_budget(num_ctx: int) -> int:
    """Most pixels one bitmap may have so that image + prompt + reply fit ``num_ctx``: 8192 gives about 4.6k visual
    tokens, 4.7 Mpx, a 2575 px A4 long side. Every bitmap sent to the model is capped with it."""
    return max(1, num_ctx - PROMPT_TOKENS - OUTPUT_RESERVE_TOKENS) * PX_PER_TOKEN


def side_for_pixels(size: tuple[int, int], max_pixels: int | None) -> int:
    """Longest side a bitmap of ``size``'s aspect may have inside ``max_pixels`` (no limit when None)."""
    if not max_pixels:
        return 10**9
    long, short = max(size), max(1, min(size))
    return max(1, int((max_pixels * long / short) ** 0.5))


def dpi_equivalent(size: tuple[int, int]) -> float:
    return max(size) / A4_LONG_IN


def sharpness(img: PILImage.Image) -> float | None:
    """Fine detail over coarse detail, at about 100 dpi: the RMS of the image minus a 1 px Gaussian blur of it, over
    the RMS minus a 4 px blur. Blurring removes fine detail first, so the ratio falls as a page gets blurrier; the
    ratio does not depend on contrast, so a faint but sharp scan scores like a dark one. None: a blank page."""
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    grey = img.convert("L")
    if max(grey.size) > _SHARPNESS_SIDE:
        grey.thumbnail((_SHARPNESS_SIDE, _SHARPNESS_SIDE), Image.Resampling.LANCZOS)
    fine = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1)))).rms[0]
    coarse = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(4)))).rms[0]
    return round(fine / coarse, 3) if coarse > 0.5 else None


def contrast(img: PILImage.Image) -> float | None:
    """Paper minus ink: grey level p90 minus p0.2 of the native image (measured: faint scan 91, every other corpus page
    156 or more). None for a blank page (one grey level)."""
    hist = img.convert("L").histogram()
    total, seen, ink, paper = sum(hist), 0, None, 0
    for level, count in enumerate(hist):
        seen += count
        ink = level if ink is None and seen >= 0.002 * total else ink
        if seen >= 0.9 * total:
            paper = level
            break
    spread = paper - (ink or 0)
    return float(spread) if spread > 0 else None


def read_side(size: tuple[int, int], dpi: float, max_side: int, max_pixels: int | None) -> int:
    """Long side of the normal read's bitmap of a frame of ``size`` (``decode_frames`` defaults)."""
    limit = min(max_side, side_for_pixels(size, max_pixels))
    return limit if max(size) > limit or dpi < LOW_DPI else max(size)


def _ink_rows(img: PILImage.Image) -> list[int]:
    """Ink per pixel row (0 = empty), on a copy at most 1000 rows high; index i covers rows i/len of the page."""
    from PIL import Image, ImageOps

    grey = ImageOps.invert(img.convert("L"))
    return list(grey.resize((1, min(1000, grey.height)), Image.Resampling.BOX).tobytes())


def _cut(ink: list[int], at: float) -> float:
    """The emptiest pixel row within ``_CUT_WINDOW`` of ``at`` (shares of the height), nearest first on a tie."""
    n = len(ink)
    lo, hi = max(0, round((at - _CUT_WINDOW) * n)), min(n - 1, round((at + _CUT_WINDOW) * n))
    best = min(range(lo, hi + 1), key=lambda i: (ink[i], abs(i - at * n)), default=round(at * n))
    return best / n


def band_boxes(img: PILImage.Image, bands: int) -> list[tuple[int, int, int, int]]:
    """``bands`` horizontal crop boxes covering the page, neighbours overlapping by ``BAND_OVERLAP``; each inner edge
    moved to an empty pixel row nearby, so no text line is cut."""
    ink, half = _ink_rows(img), BAND_OVERLAP / 2
    edges = [(_cut(ink, k / bands - half) if k else 0.0, _cut(ink, (k + 1) / bands + half) if k < bands - 1 else 1.0)
             for k in range(bands)]  # fmt: skip
    return [(0, round(top * img.height), img.width, round(bottom * img.height)) for top, bottom in edges]


def zoom_bands(img: PILImage.Image, normal_side: int, max_pixels: int | None) -> list[bytes]:
    """The zoomed reading: one band when the whole page enlarged to the pixel budget reaches ``ZOOM`` times the normal
    read (``normal_side``), else ``BANDS``. Each band is scaled with Lanczos to the budget."""
    from PIL import Image

    bands = 1 if side_for_pixels(img.size, max_pixels) >= ZOOM * normal_side else BANDS
    out = []
    for box in band_boxes(img, bands):
        crop = img.crop(box)
        side = side_for_pixels(crop.size, max_pixels or MAX_PIXELS)
        factor = side / max(crop.size)
        crop = crop.resize(
            (max(1, round(crop.width * factor)), max(1, round(crop.height * factor))), Image.Resampling.LANCZOS
        )
        buf = io.BytesIO()
        crop.save(buf, format="PNG")
        out.append(buf.getvalue())
    return out


def decode_source(data: bytes, page: int) -> PILImage.Image | None:
    """Frame ``page`` (1-based) upright, RGB, levelled, at its own resolution: the source of the zoomed reading."""
    from PIL import Image, ImageOps

    register_heif()
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    img = Image.open(io.BytesIO(data))
    if not 1 <= page <= getattr(img, "n_frames", 1):
        return None
    img.seek(page - 1)
    return deskew(ImageOps.exif_transpose(img.copy()).convert("RGB"))[0]


def _row_variance(ink: PILImage.Image, angle: float) -> float:
    """Variance of the row sums of ``ink`` (ink = 255) rotated by ``angle``: text lines make it large when level."""
    from PIL import Image

    rows = ink.rotate(angle, resample=Image.Resampling.BILINEAR).resize((1, ink.height), Image.Resampling.BOX).tobytes()
    mean = sum(rows) / len(rows)
    return sum((r - mean) ** 2 for r in rows) / len(rows)


def estimate_skew(img: PILImage.Image) -> float:
    """Tilt of the text lines in degrees (counter-clockwise positive: rotate the image by it to level the page), within
    ±``DESKEW_MAX_DEG``. Projection profile: the angle whose rotated, binarised copy has the largest row-profile
    variance, found coarse (0.5°) then fine (0.1°). 0.0 for a blank page or a tilt below ``DESKEW_MIN_DEG``."""
    from PIL import Image, ImageOps

    grey = img.convert("L")
    grey.thumbnail((_DESKEW_SIDE, _DESKEW_SIDE), Image.Resampling.BOX)
    grey = ImageOps.autocontrast(grey, cutoff=1)
    low, high = grey.getextrema()
    low, high = int(low), int(high)  # type: ignore[call-overload]  # getextrema of "L" is a (min, max) pair
    cut = (low + high) // 2
    ink = grey.point([255 if v < cut else 0 for v in range(256)])
    if low == high or ink.getbbox() is None:
        return 0.0
    coarse = [i * 0.5 for i in range(-int(DESKEW_MAX_DEG * 2), int(DESKEW_MAX_DEG * 2) + 1)]
    best = max(coarse, key=lambda a: (_row_variance(ink, a), -abs(a)))
    fine = [round(best + i * 0.1, 1) for i in range(-5, 6) if abs(best + i * 0.1) <= DESKEW_MAX_DEG]
    best = max(fine, key=lambda a: (_row_variance(ink, a), -abs(a)))
    return best if abs(best) >= DESKEW_MIN_DEG else 0.0


def deskew(img: PILImage.Image) -> tuple[PILImage.Image, float]:
    """``img`` levelled (rotated about its centre, canvas kept, corners filled with the page's background) and the
    angle removed; the same image and 0.0 when the tilt is below ``DESKEW_ROTATE_DEG``."""
    from PIL import Image

    angle = estimate_skew(img)
    if abs(angle) < DESKEW_ROTATE_DEG:
        return img, 0.0
    rgb = img.convert("RGB")
    last = (rgb.width - 1, rgb.height - 1)
    corners = [rgb.getpixel(xy) for xy in ((0, 0), (last[0], 0), (0, last[1]), last)]
    fill = tuple(sorted(int(c[i]) for c in corners)[2] for i in range(3))  # type: ignore[index]  # RGB pixels
    return rgb.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=fill), angle


def fit(
    img: PILImage.Image, max_side: int, upscale_side: int, max_pixels: int | None = None
) -> tuple[PILImage.Image, int]:
    """Shrink to ``max_side``, or enlarge with Lanczos to ``upscale_side``; neither passes the ``max_pixels`` budget.
    Returns the image and the upscaled long side (0 = not upscaled)."""
    from PIL import Image

    side = max(img.size)
    max_side = min(max_side, side_for_pixels(img.size, max_pixels))
    upscale_side = min(upscale_side, max_side)
    if side > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    elif upscale_side > side:
        factor = upscale_side / side
        size = (max(1, round(img.width * factor)), max(1, round(img.height * factor)))
        return img.resize(size, Image.Resampling.LANCZOS), max(size)
    return img, 0


def decode_frames(
    data: bytes,
    max_side: int = 2000,
    *,
    upscale_side: int | None = None,
    measure: bool = True,
    max_pixels: int | None = None,
    only: Sequence[int] | None = None,
) -> list[Frame]:
    """All frames (multi-page TIFF → several pages), upright, RGB. Longer than ``max_side``: shrunk to it. Shorter
    than ``upscale_side``: enlarged to it (Lanczos); by default (None) only a frame below ``LOW_DPI`` is, to
    ``max_side``. ``measure`` adds the sharpness score. ``max_pixels`` is the model pixel budget.
    ``only``: the 1-based frames to decode (default all)."""
    from PIL import Image, ImageOps

    register_heif()
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    img = Image.open(io.BytesIO(data))
    frames = []
    for frame in [n - 1 for n in only] if only is not None else range(getattr(img, "n_frames", 1)):
        img.seek(frame)
        page = ImageOps.exif_transpose(img.copy()).convert("RGB")
        dpi = dpi_equivalent(page.size)
        sharp, faint = (sharpness(page), contrast(page)) if measure else (None, None)
        page, skew = deskew(page)
        target = upscale_side if upscale_side is not None else (max_side if dpi < LOW_DPI else 0)
        page, upscaled = fit(page, max_side, target, max_pixels)
        buf = io.BytesIO()
        page.save(buf, format="PNG")
        frames.append(Frame(buf.getvalue(), dpi, sharp, upscaled, skew, faint))
    return frames


def to_png(data: bytes, max_side: int = 2000) -> list[bytes]:
    """All frames as PNG, as the model reads them (low-resolution frames upscaled, see ``decode_frames``)."""
    return [f.png for f in decode_frames(data, max_side, measure=False)]
