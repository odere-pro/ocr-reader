from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from domain.checks.gates import LOW_DPI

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
    return max(1, num_ctx - PROMPT_TOKENS - OUTPUT_RESERVE_TOKENS) * PX_PER_TOKEN


def side_for_pixels(size: tuple[int, int], max_pixels: int | None) -> int:
    if not max_pixels:
        return 10**9
    long, short = max(size), max(1, min(size))
    return max(1, int((max_pixels * long / short) ** 0.5))


def dpi_equivalent(size: tuple[int, int]) -> float:
    return max(size) / A4_LONG_IN


def sharpness(img: PILImage.Image) -> float | None:
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    grey = img.convert("L")
    if max(grey.size) > _SHARPNESS_SIDE:
        grey.thumbnail((_SHARPNESS_SIDE, _SHARPNESS_SIDE), Image.Resampling.LANCZOS)
    fine = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(1)))).rms[0]
    coarse = ImageStat.Stat(ImageChops.difference(grey, grey.filter(ImageFilter.GaussianBlur(4)))).rms[0]
    return round(fine / coarse, 3) if coarse > 0.5 else None


def contrast(img: PILImage.Image) -> float | None:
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
    limit = min(max_side, side_for_pixels(size, max_pixels))
    return limit if max(size) > limit or dpi < LOW_DPI else max(size)


def _ink_rows(img: PILImage.Image) -> list[int]:
    from PIL import Image, ImageOps

    grey = ImageOps.invert(img.convert("L"))
    return list(grey.resize((1, min(1000, grey.height)), Image.Resampling.BOX).tobytes())


def _cut(ink: list[int], at: float) -> float:
    n = len(ink)
    lo, hi = max(0, round((at - _CUT_WINDOW) * n)), min(n - 1, round((at + _CUT_WINDOW) * n))
    best = min(range(lo, hi + 1), key=lambda i: (ink[i], abs(i - at * n)), default=round(at * n))
    return best / n


def band_boxes(img: PILImage.Image, bands: int) -> list[tuple[int, int, int, int]]:
    ink, half = _ink_rows(img), BAND_OVERLAP / 2
    edges = [(_cut(ink, k / bands - half) if k else 0.0, _cut(ink, (k + 1) / bands + half) if k < bands - 1 else 1.0)
             for k in range(bands)]  # fmt: skip
    return [(0, round(top * img.height), img.width, round(bottom * img.height)) for top, bottom in edges]


def zoom_bands(img: PILImage.Image, normal_side: int, max_pixels: int | None) -> list[bytes]:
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
    from PIL import Image, ImageOps

    register_heif()
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    img = Image.open(io.BytesIO(data))
    if not 1 <= page <= getattr(img, "n_frames", 1):
        return None
    img.seek(page - 1)
    return deskew(ImageOps.exif_transpose(img.copy()).convert("RGB"))[0]


def _row_variance(ink: PILImage.Image, angle: float) -> float:
    from PIL import Image

    rows = ink.rotate(angle, resample=Image.Resampling.BILINEAR).resize((1, ink.height), Image.Resampling.BOX).tobytes()
    mean = sum(rows) / len(rows)
    return sum((r - mean) ** 2 for r in rows) / len(rows)


def estimate_skew(img: PILImage.Image) -> float:
    from PIL import Image, ImageOps

    grey = img.convert("L")
    grey.thumbnail((_DESKEW_SIDE, _DESKEW_SIDE), Image.Resampling.BOX)
    grey = ImageOps.autocontrast(grey, cutoff=1)
    low, high = grey.getextrema()
    low, high = int(low), int(high)  # type: ignore[call-overload]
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
    from PIL import Image

    angle = estimate_skew(img)
    if abs(angle) < DESKEW_ROTATE_DEG:
        return img, 0.0
    rgb = img.convert("RGB")
    last = (rgb.width - 1, rgb.height - 1)
    corners = [rgb.getpixel(xy) for xy in ((0, 0), (last[0], 0), (0, last[1]), last)]
    fill = tuple(sorted(int(c[i]) for c in corners)[2] for i in range(3))  # type: ignore[index]
    return rgb.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=fill), angle


def fit(
    img: PILImage.Image, max_side: int, upscale_side: int, max_pixels: int | None = None
) -> tuple[PILImage.Image, int]:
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
    return [f.png for f in decode_frames(data, max_side, measure=False)]
