"""IBANs of a statement header, and which one is the account's. Pure."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from domain.report import BankInfo

if TYPE_CHECKING:
    from domain.banks import BankRule

IBAN_RE = re.compile(r"\b([A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?)\b")
FOOTER_IBAN = "Footer IBAN"
"""Marks a code that may belong to a counterparty, also in a second pass."""


def iban_valid(iban: str) -> bool:
    s = iban.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    digits = "".join(str(int(ch, 36)) for ch in s[4:] + s[:4])
    return int(digits) % 97 == 1


def valid_ibans(text: str) -> list[str]:
    return [i for m in IBAN_RE.findall(text.upper()) if iban_valid(i := m.replace(" ", ""))]


_IBAN_LABELS = frozenset({"iban", "konto", "kontonr", "kontonummer", "kontots", "account", "number", "no", "nr"})
"""Only these words may stand before the account's own IBAN. "Konto för skatt" labels another one."""


def _only(ibans: list[str]) -> str | None:
    """The one IBAN of the list, however often it is printed. Of several, which is the account's is a guess."""
    return ibans[0] if len(set(ibans)) == 1 else None


def _ibans_of_bank(ibans: list[str], bank: BankInfo, rule: BankRule | None) -> list[str]:
    """Those of the bank's country and bank code; none when nothing but IBANs names the bank."""
    if rule is None or rule.country is None or all(e.startswith("IBAN") for e in bank.evidence):
        return []
    codes = tuple(rule.iban_codes) or ("",)
    return [i for i in ibans if i[:2] == rule.country and i[4:].startswith(codes)]


def _is_iban_labelled(line: str) -> bool:
    upper = line.upper()
    m = IBAN_RE.search(upper)
    words = re.findall(r"[^\W\d_]+", upper[: m.start()].lower()) if m else []
    return bool(words) and _IBAN_LABELS.issuperset(words)


def account_iban(text: str, bank: BankInfo, rule: BankRule | None) -> str | None:
    """The IBAN above the rows: of several the one of the bank, else the labelled one. One below the rows may be a
    counterparty's: it has to be the only one of a bank found by other evidence."""
    head = [ln for ln in text.splitlines() if not ln.startswith(FOOTER_IBAN)]
    foot = [ln for ln in text.splitlines() if ln.startswith(FOOTER_IBAN)]
    labelled = [ln for ln in head if _is_iban_labelled(ln)]
    if not (own := valid_ibans("\n".join(head))):
        return _only(_ibans_of_bank(valid_ibans("\n".join(foot)), bank, rule))
    own = _ibans_of_bank(own, bank, rule) or own
    return _only(own) or _only([i for i in valid_ibans("\n".join(labelled)) if i in own])
