import re
import tomllib
from pathlib import Path

import pytest

from wiring import ReaderConfig

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8").split("## Bank registry keys")[0]
ROWS = dict(re.findall(r"^\| `(\w+)` \| ([^|]+) \|", DOC, re.MULTILINE))
FILE_ONLY = {"preset"}


@pytest.mark.req("REQ-32")
def test_every_config_key_has_one_doc_row() -> None:
    fields = set(ReaderConfig.model_fields)
    assert set(ROWS) - FILE_ONLY == fields


@pytest.mark.req("REQ-32")
@pytest.mark.parametrize("key", sorted(k for k, v in ROWS.items() if v.strip().startswith("`") and k not in FILE_ONLY))
def test_each_documented_default_is_the_code_default(key: str) -> None:
    documented = tomllib.loads(f"v = {ROWS[key].strip().strip('`')}")["v"]
    actual = getattr(ReaderConfig(), key)
    expected = str(actual) if isinstance(actual, Path) else list(actual) if isinstance(actual, tuple) else actual
    assert documented == expected or Path(documented).expanduser() == actual


@pytest.mark.req("REQ-32")
def test_example_file_sets_only_documented_keys() -> None:
    example = tomllib.loads((ROOT / "ocr-reader.toml.example").read_text(encoding="utf-8"))
    assert set(example) <= set(ROWS)
