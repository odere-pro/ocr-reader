from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from domain.kernel.report import Gate

LOW_QUALITY_INPUT = "low_quality_input"
LOW_DPI = 160
LOW_DPI_FLOOR = 120
MIN_SHARPNESS = 0.3
MIN_CONTRAST = 140


@dataclass(frozen=True)
class PageQuality:
    dpi: float | None = None
    sharpness: float | None = None
    contrast: float | None = None
    upscaled_to: int = 0
    skew_deg: float = 0.0


def low_quality_warning(page: int, reason: str) -> str:
    return f"page {page}: {LOW_QUALITY_INPUT}: {reason}"


def quality_warnings(page: int, q: PageQuality) -> list[str]:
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
    out = []
    if q.dpi is not None and q.dpi < LOW_DPI_FLOOR:
        out.append(f"{q.dpi:.0f} dpi-equivalent (below {LOW_DPI_FLOOR})")
    if q.sharpness is not None and q.sharpness < MIN_SHARPNESS:
        out.append(f"blurred, sharpness {q.sharpness:.2f} (below {MIN_SHARPNESS})")
    if q.contrast is not None and q.contrast < MIN_CONTRAST:
        out.append(f"low contrast {q.contrast:.0f} (below {MIN_CONTRAST})")
    return out


def zoom_skip_reason(q: PageQuality) -> str | None:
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
    pages = sorted(p for p in row_pages if p in quality and quality_warnings(p, replace(quality[p], skew_deg=0)))
    problems = [f"page {p}: {x}" for p in pages for x in _quality_problems(quality[p], p in verified, p in zoomed)]
    if not pages:
        return Gate(name="input_quality", passed=True, applicable=False, detail="no low-resolution or blurred page")
    if not problems:
        detail = f"page(s) {', '.join(map(str, pages))}: rows balance-verified, zoomed reading made"
        return Gate(name="input_quality", passed=True, detail=detail)
    return Gate(name="input_quality", passed=False, detail="; ".join(problems[:5]) + ": text cells cannot be verified")
