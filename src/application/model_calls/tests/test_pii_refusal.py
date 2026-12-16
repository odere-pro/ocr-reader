# pii-scan: synthetic

from __future__ import annotations

import pytest

from adapters.models.local import LocalLanguageModel, PiiRefusedError
from adapters.models.tests.test_text_tokens import UsageProvider
from application.model_calls import agents, bank_id
from application.model_calls.untrusted import find_pii, mask_header_text, mask_numbers, mask_sample_cell
from domain.kernel.errors import ModelCallFailed
from tests.test_use_case import GOOD_RECIPE, odd_csv, req, service

CARD = "Kort 4111 1111 1111 1111 ICA"
PNR = "Swish 121212-1212"
IBAN = "Konto SE45 5000 0000 0583 9825 7466"
ACCOUNT = "Lön 1212121212"


class SeenProvider(UsageProvider):
    def __init__(self, answer) -> None:
        super().__init__(answer)
        self.prompts: list[str] = []

    def complete_json(self, *, model, system, prompt, schema):
        self.prompts.append(prompt)
        return super().complete_json(model=model, system=system, prompt=prompt, schema=schema)


@pytest.mark.req("REQ-34")
@pytest.mark.parametrize(
    ("text", "kind"), [(CARD, "card"), (PNR, "personal_id"), (IBAN, "iban"), (ACCOUNT, "account_number")]
)
def test_find_pii_names_the_kind_of_an_unmasked_number(text: str, kind: str):
    assert find_pii(text) == [kind]


@pytest.mark.req("REQ-34")
@pytest.mark.parametrize("text", [CARD, PNR, IBAN, ACCOUNT, f"{IBAN} {CARD} {PNR}"])
def test_find_pii_accepts_text_after_each_mask(text: str):
    assert find_pii(mask_numbers(text)) == []
    assert find_pii(mask_header_text(text)) == []
    assert find_pii(mask_sample_cell(text)) == []


@pytest.mark.req("REQ-34")
def test_find_pii_accepts_dates_amounts_and_empty_text():
    assert find_pii("") == []
    assert find_pii("2026-09-28;Hyra;-1 234,50;12 345 678,00") == []


@pytest.mark.req("REQ-34")
@pytest.mark.parametrize("text", [CARD, PNR, IBAN, ACCOUNT])
def test_the_gateway_refuses_an_unmasked_prompt_before_the_model_sees_it(text: str):
    provider = SeenProvider(GOOD_RECIPE)
    with pytest.raises(PiiRefusedError) as refused:
        LocalLanguageModel(provider).complete_json(model="m", system="s", prompt=f"rows: {text}", schema={})
    assert isinstance(refused.value, ModelCallFailed)
    assert provider.prompts == []
    assert text not in str(refused.value)


@pytest.mark.req("REQ-34")
def test_a_parse_with_numbers_in_the_preamble_reaches_the_model_masked():
    provider = SeenProvider(GOOD_RECIPE)
    svc, _, _ = service(llm=LocalLanguageModel(provider))
    result = svc.parse(req("odd.csv", odd_csv(preamble=(f"Kontoutdrag {IBAN}", CARD, PNR, ACCOUNT))))
    assert provider.prompts
    assert all(find_pii(p) == [] for p in provider.prompts)
    assert result.ok


@pytest.mark.req("REQ-34")
def test_a_refused_text_call_ends_in_a_failed_result_and_the_model_never_sees_the_number(monkeypatch):
    monkeypatch.setattr(agents, "mask_numbers", lambda text, **_: text)
    monkeypatch.setattr(agents, "mask_sample_cell", lambda cell, max_len=48: cell)
    monkeypatch.setattr(bank_id, "mask_header_text", lambda text: text)
    provider = SeenProvider(GOOD_RECIPE)
    svc, _, _ = service(llm=LocalLanguageModel(provider))
    result = svc.parse(req("odd.csv", odd_csv(preamble=(CARD,))))
    assert all(find_pii(p) == [] for p in provider.prompts)
    assert not result.ok
    assert result.metadata.error_code
