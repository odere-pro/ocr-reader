# pii-scan: synthetic

from __future__ import annotations

import re

from domain.values import parse_amount, parse_date
from domain.values.ibans import IBAN_RE

MAX_CELL_CHARS = 48
HEADER_IBAN_CHARS = 8

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_FENCE_TAG_RE = re.compile(r"<\s*/?\s*untrusted_[a-z_]*\s*>", re.I)


def fence_text(text: str, tag: str, max_chars: int | None = None) -> str:
    clean = _FENCE_TAG_RE.sub("", _CONTROL_RE.sub("", text or ""))
    clean = re.sub(rf"<\s*/?\s*{re.escape(tag)}\s*>", "", clean, flags=re.I)
    return clean[:max_chars] if max_chars is not None else clean


def fenced(text: str, tag: str, max_chars: int | None = None) -> str:
    return f"<{tag}>\n{fence_text(text, tag, max_chars)}\n</{tag}>"


_LONG_DIGITS_RE = re.compile(r"\d{10,}")
_CARD_RE = re.compile(r"(?<!\d)\d{4}(?:[ -]\d{4}){2,4}(?!\d)")
_PNR_RE = re.compile(r"(?<!\d)\d{6}(?:\d{2})?[-+]\d{4}(?!\d)")
_DIGIT_RE = re.compile(r"\d")


def _nines(m: re.Match[str]) -> str:
    return _DIGIT_RE.sub("9", m.group())


def mask_numbers(text: str, *, keep_iban_chars: int = 2) -> str:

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
    for m in IBAN_RE.finditer(text):
        out += [ids(text[pos : m.start()]), iban(m)]
        pos = m.end()
    return "".join([*out, ids(text[pos:])])


def mask_sample_cell(cell: str, max_len: int = MAX_CELL_CHARS) -> str:
    text = _CONTROL_RE.sub("", cell or "")
    stripped = text.strip()
    shaped = parse_date(stripped) is not None or parse_amount(stripped) is not None
    ids = _LONG_DIGITS_RE.search(stripped) or _CARD_RE.search(stripped) or _PNR_RE.search(stripped)
    if stripped and shaped and not ids:
        return text[:max_len]
    return mask_numbers(text)[:max_len]


def mask_header_text(text: str) -> str:
    return mask_numbers(text, keep_iban_chars=HEADER_IBAN_CHARS)


_PII_PATTERNS = (("card", _CARD_RE), ("personal_id", _PNR_RE), ("account_number", _LONG_DIGITS_RE))


def _iban_unmasked(iban: str) -> bool:
    return any(ch != "0" for ch in iban.replace(" ", "")[HEADER_IBAN_CHARS:])


def _digits_unmasked(found: str) -> bool:
    return any(ch != "9" for ch in _DIGIT_RE.findall(found))


def find_pii(text: str) -> list[str]:
    kinds = ["iban"] if any(_iban_unmasked(m.group()) for m in IBAN_RE.finditer(text)) else []
    rest = IBAN_RE.sub(" ", text)
    kinds += [
        kind for kind, pattern in _PII_PATTERNS if any(_digits_unmasked(m.group()) for m in pattern.finditer(rest))
    ]
    return kinds
