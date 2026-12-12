"""Importing the package (and ``ocr-reader --help``) loads no PDF, image or spreadsheet library; the
readers import them inside the functions that need them. (defusedxml is light and loaded on purpose by the wiring and
the CLI to harden stdlib XML parsing, so it is not on the list.)"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

HEAVY = ("pdfplumber", "pdfminer", "pypdfium2", "pypdfium2_raw", "PIL", "pillow_heif", "python_calamine")  # fmt: skip

_REPORT = "import json, sys; print(json.dumps(sorted({m.split('.')[0] for m in sys.modules})))"


def _loaded(code: str) -> set[str]:
    out = subprocess.run(  # noqa: S603 - fixed code from this file, run by the test interpreter
        [sys.executable, "-I", "-c", f"{code}\n{_REPORT}"], capture_output=True, text=True, check=True, timeout=60
    )
    return set(json.loads(out.stdout.strip().splitlines()[-1]))


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize(
    "code",
    [
        "import ocr_reader",
        "import adapters.readers",
        "from adapters.readers import FileReader, camt053, detect, images, mt940, ofx, pdf, pdf_layout, sheets, text",
    ],
)
def test_import_loads_no_heavy_reader_library(code: str):
    assert _loaded(code) & set(HEAVY) == set()


@pytest.mark.req("REQ-27")
def test_cli_help_loads_no_heavy_reader_library():
    code = (
        "import contextlib, io, sys\n"
        "sys.argv = ['ocr-reader', '--help']\n"
        "from adapters.cli import main\n"
        "with contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(SystemExit):\n"
        "    main()"
    )
    assert _loaded(code) & set(HEAVY) == set()


@pytest.mark.req("REQ-27")
def test_reading_still_loads_the_library_it_needs():
    png = "b'\\x89PNG\\r\\n\\x1a\\n' + bytes.fromhex(" + repr(_PNG_TAIL) + ")"
    code = f"from adapters.readers import FileReader\nassert FileReader().read({png}, 'a.png').pages == 1"
    assert "PIL" in _loaded(code)


_PNG_TAIL = (
    "0000000d4948445200000001000000010802000000907753de0000000c49444154789c63606060000000040001f6"
    "1738550000000049454e44ae426082"
)
"""A 1x1 RGB PNG after its 8-byte signature."""
