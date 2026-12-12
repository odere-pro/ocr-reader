# pii-scan: synthetic
"""Untrusted document text on its way into a prompt: fences, control-character stripping and number masking."""

from __future__ import annotations

import re

from domain.ibans import IBAN_RE
from domain.values import parse_amount, parse_date

MAX_CELL_CHARS = 48

# C0 controls except tab/newline/carriage return, plus DEL.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Any opening or closing fence tag, in any case/spacing: document text must never close (or open) a fence.
_FENCE_TAG_RE = re.compile(r"<\s*/?\s*untrusted_[a-z_]*\s*>", re.I)


def fence_text(text: str, tag: str, max_chars: int | None = None) -> str:
    """Make document text safe to put inside ``<tag>…</tag>``: no control characters, no fence tags (``tag`` or any
    ``untrusted_*`` tag, opening or closing, any case or spacing)."""
    clean = _FENCE_TAG_RE.sub("", _CONTROL_RE.sub("", text or ""))
    clean = re.sub(rf"<\s*/?\s*{re.escape(tag)}\s*>", "", clean, flags=re.I)
    return clean[:max_chars] if max_chars is not None else clean


def fenced(text: str, tag: str, max_chars: int | None = None) -> str:
    return f"<{tag}>\n{fence_text(text, tag, max_chars)}\n</{tag}>"


_LONG_DIGITS_RE = re.compile(r"\d{10,}")  # account numbers, personnummer without dash, card numbers
_CARD_RE = re.compile(r"(?<!\d)\d{4}(?:[ -]\d{4}){2,4}(?!\d)")
_PNR_RE = re.compile(r"(?<!\d)\d{6}(?:\d{2})?[-+]\d{4}(?!\d)")  # Nordic national id, 121212-1212
_DIGIT_RE = re.compile(r"\d")


def _nines(m: re.Match[str]) -> str:
    return _DIGIT_RE.sub("9", m.group())


def mask_numbers(text: str, *, keep_iban_chars: int = 2) -> str:
    """Mask IBANs (keeping the first ``keep_iban_chars`` characters and the shape) and long digit ids."""

    def iban(m: re.Match[str]) -> str:
        out, kept = [], 0
        for ch in m.group():
            if ch == " ":
                out.append(ch)
            elif kept < keep_iban_chars:
                out.append(ch)
                kept += 1
            else:
                out.append("0")
        return "".join(out)

    def ids(part: str) -> str:
        part = _CARD_RE.sub(_nines, part)
        part = _PNR_RE.sub(_nines, part)
        return _LONG_DIGITS_RE.sub(_nines, part)

    out, pos = [], 0
    for m in IBAN_RE.finditer(text):  # IBANs are masked on their own, the rest of the text separately
        out += [ids(text[pos : m.start()]), iban(m)]
        pos = m.end()
    return "".join([*out, ids(text[pos:])])


def mask_sample_cell(cell: str, max_len: int = MAX_CELL_CHARS) -> str:
    """A sample cell for the text model: dates and amounts stay as printed (the model must see their formats);
    IBANs, card numbers, national ids and other long digit runs are masked; the cell is capped at ``max_len``."""
    text = _CONTROL_RE.sub("", cell or "")
    stripped = text.strip()
    shaped = parse_date(stripped) is not None or parse_amount(stripped) is not None
    ids = _LONG_DIGITS_RE.search(stripped) or _CARD_RE.search(stripped) or _PNR_RE.search(stripped)
    if stripped and shaped and not ids:
        return text[:max_len]
    return mask_numbers(text)[:max_len]


def mask_header_text(text: str) -> str:
    """Statement header for bank identification: the IBAN keeps country, check digits and bank code (evidence for
    the bank); everything after it, national ids and long account numbers are masked."""
    return mask_numbers(text, keep_iban_chars=8)
