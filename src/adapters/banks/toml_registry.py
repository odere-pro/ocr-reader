"""``BankRegistry`` adapter backed by a TOML file (built-in ``registry.toml`` plus optional user files)."""

from __future__ import annotations

import re
import tomllib
from importlib import resources
from pathlib import Path

from domain.banks import BankRule


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class TomlBankRegistry:
    def __init__(self, *extra_files: Path) -> None:
        texts = [resources.files("adapters.banks").joinpath("registry.toml").read_text(encoding="utf-8")]
        texts += [p.read_text(encoding="utf-8") for p in extra_files]
        by_name: dict[str, BankRule] = {}
        for text in texts:
            for b in tomllib.loads(text).get("bank", []):
                by_name[b["name"]] = BankRule(
                    name=b["name"],
                    country=b.get("country"),
                    bic=[x.upper() for x in b.get("bic", [])],
                    iban_codes=list(b.get("iban_codes", [])),
                    clearing=[(int(a), int(z)) for a, z in b.get("clearing", [])],
                    names=list(b.get("names", [])),
                    headers=[list(h) for h in b.get("headers", [])],
                    has_bare_account=b.get("has_bare_account", False),
                    key=b.get("key") or _slug(b["name"]),
                    currency=b.get("currency"),
                    day_first=b.get("day_first", True),
                )
        self._rules = list(by_name.values())

    def rules(self) -> list[BankRule]:
        return list(self._rules)

    def get(self, name: str) -> BankRule | None:
        return next((r for r in self._rules if r.name.lower() == name.lower()), None)
