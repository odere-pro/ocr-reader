from __future__ import annotations

from pathlib import Path

from adapters.models import VisionResult

PDF_DIR = Path(__file__).parent / "pdf"

EXPECTED_MD = """# Consolidated income statement

EUR thousands

| Item | 2024 | 2023 |
|---|---:|---:|
| Revenue | 12,345 | 11,020 |
| Cost of sales | (7,890) | (6,950) |
| **Gross profit** | **4,455** | **4,070** |
| Operating expenses | (2,100) | (1,980) |
| Operating profit | 2,355 | 2,090 |
"""


class FakeProvider:
    name = "fake"
    base_url = "http://127.0.0.1:0"

    def __init__(self, markdown: str = EXPECTED_MD, fail_times: int = 0) -> None:
        self.markdown = markdown
        self.fail_times = fail_times
        self.calls: list[dict] = []

    def vision(self, *, model, prompt, image_png, system=None):
        from adapters.models import ProviderError

        self.calls.append({"model": model, "prompt": prompt, "image_bytes": len(image_png)})
        if self.fail_times > 0:
            self.fail_times -= 1
            raise ProviderError("simulated failure")
        return VisionResult(text=f"```markdown\n{self.markdown}```")

    def list_models(self):
        return ["fake-model"]
