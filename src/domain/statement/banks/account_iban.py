from __future__ import annotations

import re
from typing import TYPE_CHECKING

from domain.kernel.report import BankInfo
from domain.kernel.values import FOOTER_IBAN, IBAN_RE, valid_ibans

if TYPE_CHECKING:
    from domain.statement.banks.banks import BankRule

_IBAN_LABELS = frozenset({"iban", "konto", "kontonr", "kontonummer", "kontots", "account", "number", "no", "nr"})


def _only(ibans: list[str]) -> str | None:
    return ibans[0] if len(set(ibans)) == 1 else None


def _ibans_of_bank(ibans: list[str], bank: BankInfo, rule: BankRule | None) -> list[str]:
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
    head = [ln for ln in text.splitlines() if not ln.startswith(FOOTER_IBAN)]
    foot = [ln for ln in text.splitlines() if ln.startswith(FOOTER_IBAN)]
    labelled = [ln for ln in head if _is_iban_labelled(ln)]
    if not (own := valid_ibans("\n".join(head))):
        return _only(_ibans_of_bank(valid_ibans("\n".join(foot)), bank, rule))
    own = _ibans_of_bank(own, bank, rule) or own
    return _only(own) or _only([i for i in valid_ibans("\n".join(labelled)) if i in own])
