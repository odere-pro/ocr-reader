"""Text-model token usage is read per call inside the gate and summed into ``models.tokens_in/out``."""

from __future__ import annotations

import threading

import pytest

from adapters.models.local import LocalLanguageModel

from .test_use_case import GOOD_RECIPE, odd_csv, req, service


class UsageProvider:
    """Like the real providers: usage of the latest call sits on the shared object."""

    def __init__(self, answer, usage=(11, 7)) -> None:
        self.answer, self.usage = answer, usage
        self.last_usage = (0, 0)

    def complete_json(self, *, model, system, prompt, schema):
        self.last_usage = self.usage
        return self.answer


@pytest.mark.req("REQ-02")
def test_text_calls_counted_in_models_info():
    llm = LocalLanguageModel(UsageProvider(GOOD_RECIPE))
    r = service(llm=llm)[0].parse(req("odd.csv", odd_csv()))
    m = r.metadata.models
    assert m.calls >= 1 or m.tokens_in > 0
    assert m.tokens_in >= 11
    assert m.tokens_out >= 7
    assert m.tokens_in % 11 == 0
    assert m.tokens_out % 7 == 0


@pytest.mark.req("REQ-02")
def test_usage_is_per_thread():
    class Slow(UsageProvider):
        def complete_json(self, *, model, system, prompt, schema):
            self.last_usage = (len(prompt), 1)
            return {}

    lm = LocalLanguageModel(Slow({}))
    seen: dict[int, tuple[int, int]] = {}

    def run(n: int) -> None:
        lm.complete_json(model="m", system="s", prompt="x" * n, schema={})
        seen[n] = lm.last_usage

    threads = [threading.Thread(target=run, args=(n,)) for n in (3, 5, 9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert seen == {3: (3, 1), 5: (5, 1), 9: (9, 1)}
