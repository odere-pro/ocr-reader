"""Input quality of a page the model reads, and when its zoomed second reading is worth its cost.
``gates`` re-exports ``PageQuality`` and ``LOW_DPI`` for the readers and ports."""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from domain.report import Gate

LOW_QUALITY_INPUT = "low_quality_input"
LOW_DPI = 160
"""About 150 dpi. Below it, a page needs a verified chain and a zoomed reading that agrees."""
LOW_DPI_FLOOR = 120
"""Measured: scans at 100 dpi and photos at 68 dpi misread whatever two readings agree on."""
MIN_SHARPNESS = 0.3
"""Measured: a Gaussian-blurred scan scores 0.18. Every other scan or photo of the corpus and the fixtures scores 0.47
or more."""
MIN_CONTRAST = 140
"""Paper (grey p90) minus ink (p0.2). Measured: a faint scan scores 91. Every other corpus page scores 156 or more."""


@dataclass(frozen=True)
class PageQuality:
    """What the reader measured on a page's source bitmap (None: not measured, or not a scan or photo)."""

    dpi: float | None = None
    """Scan DPI, or the DPI-equivalent of a photo on A4."""
    sharpness: float | None = None
    """Blur score from Pillow only. A low score means blurred."""
    contrast: float | None = None
    """Grey p90 minus p0.2 of the native image. None means a blank page."""
    upscaled_to: int = 0
    """Long side after a Lanczos upscale of a low-resolution source. 0 means not upscaled."""
    skew_deg: float = 0.0
    """Tilt straightened before the read. 0 means level."""


def low_quality_warning(page: int, reason: str) -> str:
    return f"page {page}: {LOW_QUALITY_INPUT}: {reason}"


def quality_warnings(page: int, q: PageQuality) -> list[str]:
    """Warnings for one page the model reads: ``low_quality_input`` (resolution, blur, contrast) and the tilt."""
    out = []
    if q.dpi is not None and q.dpi < LOW_DPI:
        done = f", upscaled (Lanczos) to {q.upscaled_to} px for the model" if q.upscaled_to else ""
        out.append(low_quality_warning(page, f"low resolution, {q.dpi:.0f} dpi-equivalent (below {LOW_DPI}){done}"))
    if q.sharpness is not None and q.sharpness < MIN_SHARPNESS:
        out.append(low_quality_warning(page, f"blurred, sharpness {q.sharpness:.2f} (below {MIN_SHARPNESS})"))
    if q.contrast is not None and q.contrast < MIN_CONTRAST:
        out.append(low_quality_warning(page, f"low contrast, {q.contrast:.0f} (below {MIN_CONTRAST})"))
    if q.skew_deg:
        out.append(f"page {page}: tilted {q.skew_deg:+.1f} degrees, straightened before the model read it")
    return out


def input_defects(q: PageQuality) -> list[str]:
    """What fails ``input_quality`` for a page with rows whatever its readings say: below ``LOW_DPI_FLOOR``, blurred
    or faint. Every reading of such a page shares its defect."""
    out = []
    if q.dpi is not None and q.dpi < LOW_DPI_FLOOR:
        out.append(f"{q.dpi:.0f} dpi-equivalent (below {LOW_DPI_FLOOR})")
    if q.sharpness is not None and q.sharpness < MIN_SHARPNESS:
        out.append(f"blurred, sharpness {q.sharpness:.2f} (below {MIN_SHARPNESS})")
    if q.contrast is not None and q.contrast < MIN_CONTRAST:
        out.append(f"low contrast {q.contrast:.0f} (below {MIN_CONTRAST})")
    return out


def zoom_skip_reason(q: PageQuality) -> str | None:
    """Why the zoomed second reading of a page read from its image alone is not made, or None: make it.

    Latency: The zoomed reading costs one model call per band (1-2 per page) and only decides
    ``ocr_cross_read``. On a page whose input fails ``input_quality`` whatever its readings say, it cannot change the
    status or a row, so it is skipped. Every other page keeps it, including clean pages whose balance chain verifies:
    a chain checks money, not text, and the measured "CIRCLE K" misread of the 300 dpi scan is caught only by it."""
    defects = input_defects(q)
    return f"input_quality fails anyway ({'; '.join(defects)})" if defects else None


def _quality_problems(q: PageQuality, verified: bool, zoomed: bool) -> list[str]:
    out = []
    if q.dpi is not None and LOW_DPI_FLOOR <= q.dpi < LOW_DPI:
        out += [f"{q.dpi:.0f} dpi and some rows not balance-verified"] if not verified else []
        out += [f"{q.dpi:.0f} dpi and no zoomed reading"] if not zoomed else []
    return out + input_defects(q)


def input_quality_gate(
    quality: Mapping[int, PageQuality],
    row_pages: AbstractSet[int],
    verified: AbstractSet[int],
    zoomed: AbstractSet[int],
) -> Gate:
    """A page with rows fails below ``LOW_DPI_FLOOR``, blurred or faint: every reading of such a page shares its
    defect (measured: "CIRCLE K" for "CIRKLE K" in both readings of the blurred and the faint scans). Between the
    floor and ``LOW_DPI`` it also needs every row balance-verified (``verified``: pages) and a zoomed reading
    (``zoomed``: pages), which ``ocr_cross_read`` compares; a balance chain checks money, not text."""
    pages = sorted(p for p in row_pages if p in quality and quality_warnings(p, replace(quality[p], skew_deg=0)))
    problems = [f"page {p}: {x}" for p in pages for x in _quality_problems(quality[p], p in verified, p in zoomed)]
    if not pages:
        return Gate(name="input_quality", passed=True, applicable=False, detail="no low-resolution or blurred page")
    if not problems:
        detail = f"page(s) {', '.join(map(str, pages))}: rows balance-verified, zoomed reading made"
        return Gate(name="input_quality", passed=True, detail=detail)
    return Gate(name="input_quality", passed=False, detail="; ".join(problems[:5]) + ": text cells cannot be verified")
