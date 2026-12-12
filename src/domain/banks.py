"""Rule-based bank detection from statement header text and table headers. Pure."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from domain.date_checks import statement_period
from domain.ibans import FOOTER_IBAN, IBAN_RE, account_iban, iban_valid, valid_ibans
from domain.mapping import ALIASES, norm_header
from domain.report import AccountInfo, BankInfo
from domain.values import CURRENCY_CODES

# Evidence weights; confidences combine as 1 - Π(1 - w).
W_BIC = 0.95
W_IBAN = 0.9
W_HEADER = 0.85
W_NAME = 0.8
W_CLEARING_LABELLED = 0.7
ACCEPT = 0.8  # rule result accepted without asking a model
MARGIN = 0.2  # …and at least this far ahead of the runner-up


@dataclass
class BankRule:
    name: str
    country: str | None = None
    bic: list[str] = field(default_factory=list)
    iban_codes: list[str] = field(default_factory=list)  # bank-code part of the IBAN (SE: 3 digits)
    clearing: list[tuple[int, int]] = field(default_factory=list)  # Swedish clearing-number ranges
    names: list[str] = field(default_factory=list)
    headers: list[list[str]] = field(default_factory=list)
    has_bare_account: bool = False  # prints its account number without a label, first on a line above the header
    key: str | None = None  # stable id for host apps, never renamed
    currency: str | None = None
    day_first: bool = True


@dataclass
class Detection:
    info: BankInfo
    candidates: list[tuple[str, float, list[str]]]  # (bank, confidence, evidence) best first
    account: AccountInfo
    accepted: bool  # confident enough to skip the model


_BIC_RE = re.compile(r"\b([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b")
_CLEARING_RE = re.compile(r"(?i)clearing(?:nummer|nr|\.? ?nr\.?|number)?\s*[:.]?\s*(\d{4})(?:-\d)?")
_ACCOUNT_RE = re.compile(r"(?i)(?:konto(?:nummer|nr)?|account(?: number| no\.?)?)\s*[:.]?\s*([\d][\d \-]{5,24}\d)")
_BARE_ACCOUNT_RE = re.compile(r"(?m)^(\d{9,20})(?=\s|$)")  # 8 digits may be a date
# A known code after the whole word: "Valutadag" and "Valuta dag" are date column headers, not currency DAG.
_CURRENCY_RE = re.compile(r"(?i)\b(?:valuta|currency)\b\s*[:.]?\s*(" + "|".join(sorted(CURRENCY_CODES)) + r")\b")


_TXN_DATE_RE = re.compile(r"\b\d{2,4}[-./]\d{1,2}[-./]\d{1,4}\b")
_TXN_AMOUNT_RE = re.compile(r"-?\d[\d \u00a0.,']*[.,]\d{2}\b")


def _is_transaction_line(line: str) -> bool:
    """A statement row: a date and an amount on one line, or a tab-separated row."""
    return bool(_TXN_DATE_RE.search(line) and _TXN_AMOUNT_RE.search(line)) or line.count("\t") >= 2


# Words that open a header line with a date ("Saldo 2024-01-31 1 234,56"): no transaction starts with one.
_LABEL_WORDS = frozenset({
    "saldo", "balance", "balanse", "ingående", "utgående", "inngående", "opening", "closing", "disponibelt",
    "aktuellt", "bokfört", "utskriven", "utskrivet", "utskriftsdatum", "printed", "created", "skapad", "period",
    "periode", "kontoperiod", "zeitraum",
})  # fmt: skip
_BALANCE_WORDS = _LABEL_WORDS | {"kr"} | {c.lower() for c in CURRENCY_CODES}
_COLUMN_FIELDS = {norm_header(a): f for f, names in ALIASES.items() for a in names}
MIN_COLUMNS = 3


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


def _is_column_header(line: str) -> bool:
    fields = {f for w in _words(line) if (f := _COLUMN_FIELDS.get(w))}
    return len(fields) >= MIN_COLUMNS and not any(ch.isdigit() for ch in line)


def _is_labelled(line: str) -> bool:
    """A dated header line by its own words alone: a label stands first, or a balance label is all it says."""
    date = _TXN_DATE_RE.search(line)
    if date is None:
        return False
    if before := _words(line[: date.start()]):
        return before[0] in _LABEL_WORDS
    rest = _words(line[date.end() :])
    return not {"saldo", "balance", "balanse"}.isdisjoint(rest) and _BALANCE_WORDS.issuperset(rest)


def _preamble(lines: list[str]) -> list[str]:
    """The lines before the first transaction: all of them when there is none. A row-like line is no transaction when
    its own words say so, or when words stand before its date and the page's first column header comes below it. Of
    the latter only those words are kept: a second pass then decides the same without the column header."""
    top = next((i for i, ln in enumerate(lines) if _is_column_header(ln)), -1)
    out: list[str] = []
    for i, line in enumerate(lines):
        kept = line
        if _is_transaction_line(line) and not _is_labelled(line):
            date = _TXN_DATE_RE.search(line)
            kept = line[: date.start()].replace("\t", " ") if date else ""
            if i >= top or not _words(kept):
                return out
        out.append(kept)
    return out


_EDGE_LINES = 6  # footer lines of page 1 read for codes
_LABELLED_BIC_RE = re.compile(
    r"\b(?:BIC|SWIFT)(?:[ /-]*(?:BIC|SWIFT|CODE|KOD|ADRESS))*\s*[:.]?\s*([A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b"
)

# A label that opens its line or column. "till konto 5555…" or a giro account may be anybody's.
_FOOTER_ACCOUNT_RE = re.compile(
    r"(?im)(?:^ ?|(?<=\t)|(?<=  ))(?:konto(?:nummer|nr)|account(?: number| no\.?)|(?:konto|account)(?= ?:))"
    r"\s{0,9}[:.]?\s{0,9}\d[\d \-]{5,24}\d"
)


def _footer_facts(lines: list[str]) -> list[str]:
    """Codes and labelled facts after the last transaction line, one per line. The words around them are dropped: a
    counterparty wrapped under the last row cannot be told from a footer. Two account numbers leave none."""
    text = "\n".join(lines)
    upper = text.upper()
    facts = [f"BIC {bic}" for bic in _LABELLED_BIC_RE.findall(upper)]
    facts += [f"{FOOTER_IBAN} {iban}" for iban in IBAN_RE.findall(upper) if iban_valid(iban)]
    clearings, accounts, currencies = (
        [" ".join(m.group(0).split()) for m in labelled.finditer(text)]
        for labelled in (_CLEARING_RE, _FOOTER_ACCOUNT_RE, _CURRENCY_RE)
    )
    is_one = len({re.sub(r"\D", "", a) for a in accounts}) == 1
    facts += [*clearings, *(accounts if is_one else []), *currencies]
    if period := statement_period(text):
        facts.append(f"Period: {period[0]} - {period[1]}")
    return facts


def header_text(markdown_or_text: str) -> str:
    """Page 1 text that can name the bank: what stands before the first transaction line, plus the codes (never the
    words) of the last lines after the last one. Table rows and everything between transaction lines are dropped, so
    "KONTOAVGIFT HANDELSBANKEN" or a wrapped "BETALNING TILL NORDEA FINANS" never counts. Works for Markdown, HTML
    tables and plain text layers; a second pass changes nothing."""
    text = re.sub(r"<table\b.*?</table\s*>", " ", markdown_or_text, flags=re.S | re.I)
    lines = text.split("\f")[0].splitlines()
    head = _preamble(lines)
    rows = [i for i, ln in enumerate(lines) if _is_transaction_line(ln)]
    foot = lines[rows[-1] + 1 :] if len(head) < len(lines) else []
    keep = [ln for ln in head if not ln.lstrip().startswith("|")]
    return "\n".join(keep + _footer_facts(foot[-_EDGE_LINES:]))


_PRINTED_BANK_RE = re.compile(
    r"(?<![\w])((?:[A-ZÅÄÖÆØ][\w'-]*\s+(?:&\s+)?){0,3}[\w&'-]*(?:sparbanken|sparbank|kreditbank|sparkassa|banken|bank|"
    r"banco|banque)(?:\s+(?:AB|ASA|AS|A/S|Nord|Väst|Öst|Syd)\b)?)",
    re.IGNORECASE,
)


def _flat(text: str) -> str:
    return re.sub(r"[^0-9a-zåäöæøü]", "", text.lower())


_BANK_WORDS = ("bank", "banken", "sparbank", "sparbanken", "sparkassa", "kreditbank", "banco", "banque")
_GENERIC = {"din", "er", "vår", "min", "your", "our", "my", "the", "en", "ett", "a", "fiktiv", "fiktiva", "fictional",
            "test", "lokala", "local", "ab", "asa", "as", "för", "for", "och", "and", "of", "kontoutdrag", "statement",
            "inte", "riktigt", "not", "real"}  # fmt: skip


def _meaningful(name: str) -> bool:
    """A real bank name, not a phrase like "Din bank" or "Fiktiv sparbank"."""
    words = re.findall(r"[^\W\d_]+", name.lower())
    rest = [w for w in words if w not in _GENERIC and w not in _BANK_WORDS]
    return bool(rest) or any(w.endswith(_BANK_WORDS) and w not in _BANK_WORDS for w in words)


def printed_bank_names(text: str) -> list[str]:
    """Bank-like names printed in the statement header ("Handels & Sparbanken", "Norrsken Bank")."""
    names = []
    for line in text.splitlines()[:15]:
        for m in _PRINTED_BANK_RE.finditer(line):
            name = m.group(1).strip()
            if _meaningful(name) and name not in names:
                names.append(name)
    return names


def _account(text: str, iban: str | None, rule: BankRule | None) -> AccountInfo:
    """IBAN, account number and currency printed in the statement header."""
    account = AccountInfo(iban=iban)
    if m := _ACCOUNT_RE.search(text):
        account.number = re.sub(r"[ \-]", "", m.group(1))
    elif rule is not None and rule.has_bare_account and (m := _BARE_ACCOUNT_RE.search(text)):
        account.number = m.group(1)
    if m := _CURRENCY_RE.search(text):
        account.currency = m.group(1).upper()
    return account


@dataclass
class _Clues:
    """What the header text and table headers offer as evidence, extracted once for all rules."""

    text: str
    bics: set[str]
    ibans: list[str]  # valid ones only
    header_sigs: set[tuple[str, ...]]
    clearings: list[int]
    issuer: str | None = None  # a bank file's own name of its bank


def _bic_evidence(r: BankRule, c: _Clues) -> tuple[float, str] | None:
    bic = next((b for b in r.bic if any(x.startswith(b[:8]) for x in c.bics)), None)
    return None if bic is None else (W_BIC, f"BIC {bic}")


def _iban_evidence(r: BankRule, c: _Clues) -> tuple[float, str] | None:
    iban = next(
        (i for i in c.ibans if i[:2] == (r.country or i[:2]) and any(i[4 : 4 + len(k)] == k for k in r.iban_codes)),
        None,
    )
    return None if iban is None else (W_IBAN, f"IBAN bank code {iban[4:7]} ({iban[:2]})")


def _header_evidence(r: BankRule, c: _Clues) -> tuple[float, str] | None:
    sigs = (tuple(norm_header(h) for h in known) for known in r.headers)
    hit = any(any(s[: len(sig)] == sig or s == sig for s in c.header_sigs) for sig in sigs)
    return (W_HEADER, "known export header") if hit else None


def _name_evidence(r: BankRule, c: _Clues) -> tuple[float, str] | None:
    # "BIC SWEDBANK" has the shape of a code (a wrapped "SWIFT SWEDBANK"): a word in that place is not a name
    found = (n for n in r.names if re.search(rf"(?<!\w)(?<!BIC ){re.escape(n)}(?!\w)", c.text, flags=re.I))
    name = next(found, None)
    return None if name is None else (W_NAME, f"name '{name}' in header text")


def _clearing_evidence(r: BankRule, c: _Clues) -> tuple[float, str] | None:
    number = next((n for n in c.clearings if any(a <= n <= z for a, z in r.clearing)), None)
    return None if number is None else (W_CLEARING_LABELLED, f"clearing number {number}")


def _issuer_evidence(r: BankRule, c: _Clues) -> tuple[float, str] | None:
    """Only a whole name counts: "SEB Kort" may be another company."""
    issuer = " ".join((c.issuer or "").split()).casefold()
    name = next((n for n in (r.name, *r.names) if n.casefold() == issuer), None)
    return None if name is None else (W_NAME, f"issuer name '{name}'")


_EVIDENCE = (_bic_evidence, _iban_evidence, _header_evidence, _name_evidence, _clearing_evidence, _issuer_evidence)


def _rank(scores: dict[str, list[tuple[float, str]]]) -> list[tuple[str, float, list[str]]]:
    """Banks with any evidence, best first; confidence = 1 - Π(1 - w)."""
    ranked = []
    for name, ev in scores.items():
        if not ev:
            continue
        miss = 1.0
        for w, _ in ev:
            miss *= 1 - w
        ranked.append((name, round(1 - miss, 4), [e for _, e in ev]))
    ranked.sort(key=lambda x: x[1], reverse=True)
    return ranked


def _other_printed_name(rule: BankRule, evidence: list[str], text: str) -> str | None:
    """Another bank's name printed in the header, when the top rule rests on column names or a clearing number."""
    if not all(e in ("known export header",) or e.startswith("clearing") for e in evidence):
        return None
    keys = [_flat(n) for n in [rule.name, *rule.names]]
    others = [p for p in printed_bank_names(text) if not any(k and k in _flat(p) for k in keys)]
    return others[0] if others else None


def _verdict(ranked: list[tuple[str, float, list[str]]], rules: list[BankRule], text: str) -> tuple[BankInfo, bool]:
    if not ranked:
        return BankInfo(), False
    top = ranked[0]
    rule = next(r for r in rules if r.name == top[0])
    other = _other_printed_name(rule, top[2], text)
    if other is not None:
        # The statement prints another bank's name: column names or a clearing number can't overrule it.
        return BankInfo(evidence=[f"printed name '{other}' differs from {top[0]} column evidence"]), False
    runner = ranked[1][1] if len(ranked) > 1 else 0.0
    info = BankInfo(
        name=top[0],
        country=rule.country,
        bic=rule.bic[0] if rule.bic else None,
        confidence=top[1],
        method="rule",
        evidence=top[2],
    )
    return info, top[1] >= ACCEPT and top[1] - runner >= MARGIN


class StatementCodes(NamedTuple):
    """The codes of the bank that keeps one statement's account; never a counterparty's."""

    iban: str | None
    bic: str | None
    issuer: str | None = None


def _pointed_at(codes: StatementCodes, rules: list[BankRule]) -> set[str]:
    bics, ibans = {codes.bic} if codes.bic else set(), [codes.iban] if codes.iban else []
    clues = _Clues("", bics, ibans, set(), [], codes.issuer)
    by_account = {r.name for r in rules if _bic_evidence(r, clues) or _iban_evidence(r, clues)}
    if codes.iban and not by_account:  # an account of no registered bank: a name cannot say otherwise
        return set()
    return by_account | {r.name for r in rules if _issuer_evidence(r, clues)}


def detect_bank(
    text: str, headers: list[list[str]], rules: list[BankRule], statements: Sequence[StatementCodes] | None = None
) -> Detection:
    """``statements``: the codes of every statement of a bank file. Only they name its bank, when all point at one; its
    text may quote anybody, so it gives no account. None for any other file."""
    text = header_text(text)
    pointed = [_pointed_at(s, rules) for s in statements or ()]
    named = set().union(*pointed)
    own = list(statements or ()) if len(named) == 1 and all(pointed) else []
    if statements is not None:
        text, headers = "", []
    upper = text.upper()
    clues = _Clues(
        text=text,
        bics={*_BIC_RE.findall(upper), *(s.bic for s in own if s.bic)},
        ibans=[*valid_ibans(text), *(s.iban for s in own if s.iban)],
        header_sigs={tuple(norm_header(h) for h in hdr if h.strip()) for hdr in headers},
        clearings=[int(c) for c in _CLEARING_RE.findall(text)],
        issuer=next((s.issuer for s in own if s.issuer), None),
    )
    scores: dict[str, list[tuple[float, str]]] = {r.name: [] for r in rules}
    for r in rules:
        scores[r.name] += [ev for check in _EVIDENCE if (ev := check(r, clues)) is not None]
    ranked = _rank(scores)
    info, accepted = _verdict(ranked, rules, text)
    if len(named) > 1:
        info, accepted, ranked = BankInfo(evidence=["statements of two banks"]), False, []
    rule = next((r for r in rules if r.name == info.name), None)
    account = _account(text, account_iban(text, info, rule), rule)
    return Detection(info=info, candidates=ranked, account=account, accepted=accepted)
