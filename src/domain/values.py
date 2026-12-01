"""Deterministic value normalisation. Formats are decided per column over all values, never per cell."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# --------------------------------------------------------------------------- text


def normalize_text(value: str | None) -> str:
    """Unicode NFC, NBSP → space, collapsed whitespace. Case and wording are kept."""
    if not value:
        return ""
    text = unicodedata.normalize("NFC", str(value)).replace(" ", " ").replace(" ", " ")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
    return " ".join(text.split())


# --------------------------------------------------------------------------- dates

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%Y%m%d",
    "%y-%m-%d",
    "%d.%m.%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d.%m.%y",
    "%d/%m/%y",
    "%m/%d/%y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%Y",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
)
MONTH_FIRST = {"%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"}
SAMPLE = 600

# Nordic, German, Spanish, French, Dutch, Polish and Ukrainian month names → English, so strptime %b/%B can read them.
_MONTHS = {
    "januari": "January", "janvier": "January", "januar": "January", "jan": "Jan",
    "februari": "February", "februar": "February", "feb": "Feb",
    "mars": "March", "märz": "March", "marts": "March", "mar": "Mar",
    "april": "April", "apr": "Apr",
    "maj": "May", "mai": "May",
    "juni": "June", "jun": "Jun",
    "juli": "July", "jul": "Jul",
    "augusti": "August", "august": "August", "aug": "Aug",
    "september": "September", "sept": "Sep", "sep": "Sep",
    "oktober": "October", "okt": "Oct", "oct": "Oct",
    "november": "November", "nov": "Nov",
    "december": "December", "dezember": "December", "des": "Dec", "dez": "Dec", "dec": "Dec",
    # Spanish
    "enero": "January", "ene": "Jan", "febrero": "February", "marzo": "March", "abril": "April", "abr": "Apr",
    "mayo": "May", "junio": "June", "julio": "July", "agosto": "August", "ago": "Aug",
    "septiembre": "September", "setiembre": "September", "octubre": "October",
    "noviembre": "November", "diciembre": "December", "dic": "Dec",
    # French
    "janv": "Jan", "février": "February", "fevrier": "February", "févr": "Feb",
    "avril": "April", "avr": "Apr", "juin": "June", "juillet": "July", "juil": "Jul",
    "août": "August", "aout": "August", "septembre": "September", "décembre": "December", "déc": "Dec",
    # Dutch
    "maart": "March", "mrt": "Mar", "mei": "May", "augustus": "August",
    # Polish (genitive as used in dates, plus nominative)
    "stycznia": "January", "styczeń": "January", "sty": "Jan", "lutego": "February", "luty": "February",
    "lut": "Feb", "marca": "March", "marzec": "March", "kwietnia": "April", "kwiecień": "April", "kwi": "Apr",
    "maja": "May", "czerwca": "June", "czerwiec": "June", "cze": "Jun", "lipca": "July", "lipiec": "July",
    "lip": "Jul", "sierpnia": "August", "sierpień": "August", "sie": "Aug", "września": "September",
    "wrzesień": "September", "wrz": "Sep", "października": "October", "październik": "October", "paź": "Oct",
    "listopada": "November", "listopad": "November", "lis": "Nov", "grudnia": "December", "grudzień": "December",
    "gru": "Dec",
    # Ukrainian (genitive as used in dates)
    "січня": "January", "лютого": "February", "березня": "March", "квітня": "April", "травня": "May",
    "червня": "June", "липня": "July", "серпня": "August", "вересня": "September", "жовтня": "October",
    "листопада": "November", "грудня": "December",
}  # fmt: skip
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _prep_date(value: str) -> str:
    text = normalize_text(value).rstrip(".")
    return _WORD_RE.sub(lambda m: _MONTHS.get(m.group(0).lower().rstrip("."), m.group(0)), text)


def parse_date_with(value: str, fmt: str) -> date | None:
    try:
        return datetime.strptime(_prep_date(value), fmt).date()
    except ValueError:
        return None


def infer_date_format(values: Iterable[str], *, day_first: bool = True, min_share: float = 0.9) -> str | None:
    """Pick the format that parses the column; ambiguity (dd/mm vs mm/dd) resolved by values > 12,
    then by the smallest date span (statement dates sit close together), then by ``day_first``."""
    vals = [v for v in (normalize_text(x) for x in values) if v]
    if not vals:
        return None
    if len(vals) > SAMPLE:  # head + tail + spread: enough to decide, bounded cost on long statements
        step = len(vals) // SAMPLE
        vals = vals[:100] + vals[::step][: SAMPLE - 200] + vals[-100:]
    probe = vals[:20]  # a few leading non-date rows ("Pending", opening balance) must not veto a format
    allowed_misses = max(2, math.ceil(len(probe) * (1 - min_share)))
    scored: list[tuple[float, int, int, str]] = []
    for fmt in DATE_FORMATS:
        misses = 0
        for v in probe:
            if parse_date_with(v, fmt) is None:
                misses += 1
                if misses > allowed_misses:
                    break  # rejected: no need to parse the rest of the probe
        if misses > allowed_misses:
            continue
        parsed = [parse_date_with(v, fmt) for v in vals]
        ok = [d for d in parsed if d]
        share = len(ok) / len(vals)
        if share < min_share:
            continue
        span = (max(ok) - min(ok)).days
        preference = 1 if (fmt in MONTH_FIRST) == day_first else 0
        scored.append((share, -span, preference, fmt))
    if not scored:
        return None
    scored.sort(key=lambda s: (s[0], s[1], s[2], -DATE_FORMATS.index(s[3])), reverse=True)
    return scored[0][3]


def parse_date(value: str) -> date | None:
    """Single value, no column context: first format that fits (ISO first)."""
    for fmt in DATE_FORMATS:
        if (d := parse_date_with(value, fmt)) is not None:
            return d
    return None


# --------------------------------------------------------------------------- amounts

CURRENCY_CODES = {
    "SEK", "NOK", "DKK", "EUR", "USD", "GBP", "CHF", "PLN", "UAH", "CZK", "HUF", "ISK", "JPY", "CAD", "AUD", "CNY",
}  # fmt: skip
CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "¥": "JPY", "₴": "UAH", "zł": "PLN"}
_CODE_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted(CURRENCY_CODES)) + r")(?![A-Za-z])")
_KR_RE = re.compile(r"(?i)(?<![a-z])(kr|kr\.|:-)(?![a-z])")
_DRCR_RE = re.compile(r"(?i)\s*(cr|dr|d|c|kredit|debet)\.?$")


def split_currency(value: str) -> tuple[str, str | None]:
    """Remove a currency code/symbol from an amount string; return (rest, ISO code or None)."""
    text = value
    code: str | None = None
    if m := _CODE_RE.search(text):
        code = m.group(1)
        text = text[: m.start()] + text[m.end() :]
    for symbol, iso in CURRENCY_SYMBOLS.items():
        if symbol in text:
            code = code or iso
            text = text.replace(symbol, "")
    text = _KR_RE.sub("", text)  # "kr" is SEK/NOK/DKK: strip, but don't guess the code
    return text.strip(), code


def currency_code(cell: str) -> tuple[str | None, bool]:
    """(code, known) of a currency cell: an empty cell and "kr" name no code and are known; other text is not."""
    text = normalize_text(cell).upper().rstrip(".")
    if re.fullmatch(r"[A-Z]{3}", text):
        return text, True
    rest, code = split_currency(text)
    return code, not rest


def _clean_amount(value: str) -> str:
    t = normalize_text(value).replace("−", "-").replace("–", "-").replace("—", "-")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
    t, _ = split_currency(t)
    return re.sub(r"\s+", "", t)


def infer_decimal_mark(values: Iterable[str]) -> str | None:
    """',' or '.' from the column's values; None when there is no evidence (e.g. whole numbers only)."""
    comma = dot = 0
    for raw in values:
        t = _clean_amount(raw).strip("()+-")
        t = _DRCR_RE.sub("", t)
        if "," in t and "." in t:
            if t.rfind(",") > t.rfind("."):
                comma += 1
            else:
                dot += 1
            continue
        m = re.search(r"([.,])(\d+)$", t)
        if not m:
            continue
        sep, digits = m.group(1), len(m.group(2))
        if digits == 3 and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t):
            # "1,234" or "1.234.567": thousands separator, so the other mark is the decimal one.
            if sep == ",":
                dot += 0.25
            else:
                comma += 0.25
        elif sep == ",":
            comma += 1
        else:
            dot += 1
    if comma == dot == 0:
        return None
    return "," if comma > dot else "."


def _strip_sign(t: str) -> tuple[str, bool]:
    """Remove DR/CR suffix, parentheses and leading/trailing minus; return (rest, negative)."""
    negative = False
    if m := _DRCR_RE.search(t):
        if m.group(1).lower() in ("dr", "d", "debet"):
            negative = True
        t = t[: m.start()]
    if t.startswith("(") and t.endswith(")"):
        negative, t = True, t[1:-1]
    if t.endswith("-"):
        negative, t = True, t[:-1]
    if t.startswith("-"):
        negative, t = True, t[1:]
    return t, negative


def _decimal_of(t: str, decimal: str) -> str | None:
    """The decimal mark used in digits-and-marks ``t``: ',' or '.', "" for none, None for invalid grouping."""
    if "," in t and "." in t:
        return "," if t.rfind(",") > t.rfind(".") else "."
    if "," not in t and "." not in t:
        return ""
    sep = "," if "," in t else "."
    groups = t.split(sep)
    if len(groups) > 2 and any(len(g) != 3 for g in groups[1:]):
        return None
    thousands = len(groups) > 2 or (sep != decimal and len(groups[-1]) == 3)
    return "" if thousands else sep


MAX_AMOUNT_DIGITS = 24  # sums of these are exact: decimal arithmetic rounds above 28 digits


def _to_decimal(t: str, dec: str) -> Decimal | None:
    if dec:
        t = t.replace("." if dec == "," else ",", "")
        if t.count(dec) > 1:
            return None
        t = t.replace(dec, ".")
    else:
        t = t.replace(",", "").replace(".", "")
    if len(t) - t.count(".") > MAX_AMOUNT_DIGITS:
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def parse_amount(value: str, decimal: str = ".") -> Decimal | None:
    """'-21 304,16', '21.304,16-', '(1,234.50)', '−59,00 kr', '1 200.00 CR', '45.00 DR' → Decimal."""  # noqa: RUF002  intentional: Unicode minus/dash/space variants are parsed on purpose
    t, negative = _strip_sign(_clean_amount(value))
    t = t.lstrip("+")
    if not t or not re.fullmatch(r"[\d.,']+", t) or not t[0].isdigit():
        return None
    t = t.replace("'", "")
    dec = _decimal_of(t, decimal)
    amount = None if dec is None else _to_decimal(t, dec)
    if amount is None:
        return None
    return -amount if negative else amount


def money(value: Decimal) -> Decimal:
    """Exact value with its real decimals, at least two (12.5 → 12.50, 1.005 → 1.005, 1.000 → 1.00). Never rounds."""
    whole, _, decimals = f"{value:f}".partition(".")
    return Decimal(f"{whole}.{decimals.rstrip('0'):0<2}")


def shows_credit_sign(value: str) -> bool:
    """True when the text itself says "money in": a leading plus or a credit suffix ('+50.00', '50.00 CR')."""
    t = _clean_amount(value)
    return t.startswith("+") or _DRCR_RE.search(t) is not None


def amount_currency(values: Sequence[str]) -> str | None:
    """Currency code found inside amount strings, if all that have one agree."""
    codes = {c for v in values if v for _, c in [split_currency(normalize_text(v))] if c}
    return codes.pop() if len(codes) == 1 else None
