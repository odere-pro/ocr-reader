"""Proof that ``samples/`` holds invented data only: each file is the output of a seeded generator, or reads as it.

The generator is standard library code that reads nothing. A file that held anything else would not match."""

from __future__ import annotations

import csv
import importlib.util
import io
import random
import re
import sys
from pathlib import Path
from types import ModuleType

import pdfplumber
import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops, ImageFilter

from application.ports import ParseOptions, ParseRequest
from wiring import ReaderConfig, build_service

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
DIGITAL = ("branded_portrait", "classic", "compact_landscape", "landscape_panel", "sections")
SCANS = ("landscape_panel", "sections")
SCAN_SEED, SCAN_DPI, BLOCK = 7, 150, 8
MAX_BLOCK = 20.0
"""Grey levels of 255. JPEG noise stays below this value."""


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("samples_generator", SAMPLES / "generator.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


GEN = _generator()
BUILT: dict[str, bytes] = GEN.files()


def truth_of(name: str) -> str:
    return BUILT[name].decode()


def rows_of(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.req("REQ-29")
@pytest.mark.parametrize("name", sorted(BUILT))
def test_each_text_sample_is_what_the_generator_writes(name: str):
    assert (SAMPLES / name).read_bytes() == BUILT[name]


@pytest.mark.req("REQ-29")
def test_the_generator_reads_nothing_and_gives_the_same_twice():
    source = (SAMPLES / "generator.py").read_text()
    rows = source[source.index("def rows()") : source.index("def sv(")]
    assert not re.search(r"open\(|read_|environ|import ", rows)
    assert GEN.rows() == GEN.rows()
    assert "Random(SEED)" in rows


@pytest.mark.req("REQ-29")
def test_every_description_is_made_of_the_invented_words():
    words = {*GEN.SHOPS, *GEN.PLACES, *GEN.BILLS, *GEN.INCOME}
    for t in GEN.rows():
        shop = any(t.text == f"{s} {p}" for s in GEN.SHOPS for p in GEN.PLACES)
        person = any(t.text == f"SWISH BETALNING {p}" for p in GEN.PEOPLE)
        assert shop or person or t.text in words, t.text


@pytest.mark.req("REQ-29")
def test_no_sample_file_is_outside_the_proof():
    proven = set(BUILT) | {"formats/statement.xlsx", "formats/statement.ods", "formats/photo_page1.jpg"}
    proven |= {f"{folder}/{v}.pdf" for folder in ("bench", "statements") for v in DIGITAL}
    proven |= {f"{folder}/{v}_scan.pdf" for folder in ("bench", "statements") for v in SCANS}
    proven |= {"generator.py", "README.md", "AGENTS.md"}
    found = {p.relative_to(SAMPLES).as_posix() for p in SAMPLES.rglob("*") if p.is_file()}
    assert {f for f in found if not f.endswith((".DS_Store", ".pyc"))} == proven


@pytest.fixture(scope="module")
def service(tmp_path_factory: pytest.TempPathFactory):
    out = tmp_path_factory.mktemp("samples")
    config = ReaderConfig(provider="none", out_dir=out / "out", recipes_dir=out / "recipes", keep_files="never")
    with build_service(config) as built:
        yield built


SPREADSHEETS = {f"formats/{n}": f"formats/{n}.truth.csv" for n in ("statement.xlsx", "statement.ods")}
BENCH = {f"bench/{v}.pdf": "bench/truth.standard.csv" for v in DIGITAL}
FULL = {f"statements/{v}.pdf": "csv/sample.standard.csv" for v in DIGITAL}


@pytest.mark.req("REQ-29")
@pytest.mark.parametrize(("name", "truth"), [*SPREADSHEETS.items(), *BENCH.items(), *FULL.items()])
def test_each_binary_sample_holds_exactly_the_generated_rows(service, name: str, truth: str):
    request = ParseRequest(
        data=(SAMPLES / name).read_bytes(),
        filename=Path(name).name,
        options=ParseOptions(expected_csv_text=truth_of(truth)),
    )
    result = service.parse(request)
    expected = rows_of(truth_of(truth))
    assert len(result.report.transactions) == len(expected)
    assert result.metadata.quality.accuracy == 1.0
    assert sorted(str(t.amount) for t in result.report.transactions) == sorted(r["amount"] for r in expected)


def page_images(path: Path, scale: float) -> list[Image.Image]:
    pdf = pdfium.PdfDocument(path.read_bytes())
    try:
        return [page.render(scale=scale).to_pil().convert("L") for page in pdf]  # type: ignore
    finally:
        pdf.close()


def as_scans(pages: list[Image.Image]) -> list[Image.Image]:
    """The same slight tilt, grey cast and speckle the committed scans were made with; the seed is part of it.

    The grey value is drawn first, as in the script that made the scans.
    """
    rng, out = random.Random(SCAN_SEED), []  # noqa: S311  # test data, not security
    for page in pages:
        img = page.rotate(rng.uniform(-0.8, 0.8), expand=False, fillcolor=255, resample=Image.Resampling.BICUBIC)
        img = img.filter(ImageFilter.GaussianBlur(0.4)).point(lambda v: int(v * 0.93 + 8))
        w, h = img.size
        for _ in range(w * h // 900):
            grey = rng.choice((90, 140, 200))
            img.putpixel((rng.randrange(w), rng.randrange(h)), grey)
        out.append(img)
    return out


def worst_block(a: Image.Image, b: Image.Image) -> float:
    """The largest mean difference of any small block, in grey levels: one other digit makes one block differ a lot."""
    diff = ImageChops.difference(a, b)
    return diff.resize((a.width // BLOCK, a.height // BLOCK), Image.Resampling.BOX).getextrema()[1]  # type: ignore[return-value]


def embedded(path: Path) -> list[Image.Image]:
    """The pictures inside a scan, not drawn again at another size."""
    with pdfplumber.open(path) as pdf:
        streams = [page.images[0]["stream"] for page in pdf.pages]
        return [Image.open(io.BytesIO(s.get_rawdata())).convert("L") for s in streams]


@pytest.mark.req("REQ-29")
@pytest.mark.parametrize("folder", ["bench", "statements"])
@pytest.mark.parametrize("variant", SCANS)
def test_each_scan_is_a_picture_of_its_digital_twin(folder: str, variant: str):
    """The measure tells other rows apart."""
    expected = as_scans(page_images(SAMPLES / folder / f"{variant}.pdf", SCAN_DPI / 72))
    scans = embedded(SAMPLES / folder / f"{variant}_scan.pdf")
    assert [s.size for s in scans] == [e.size for e in expected]
    assert max(worst_block(e, s) for e, s in zip(expected, scans, strict=True)) < MAX_BLOCK
    assert worst_block(expected[0], scans[1]) > 4 * MAX_BLOCK


@pytest.mark.req("REQ-29")
def test_the_photo_is_a_picture_of_the_first_rows():
    """The same page as ``bench/classic.pdf``, turned and blurred, up to the last of its 20 rows. Above them only the
    period and the page number differ, because the photographed statement is shorter."""
    pdf = pdfium.PdfDocument((SAMPLES / "bench" / "classic.pdf").read_bytes())
    page = pdf[0].render(scale=2).to_pil().convert("RGB")
    pdf.close()
    turned = page.rotate(1.5, expand=True, fillcolor=(235, 232, 225), resample=Image.Resampling.BICUBIC)
    expected = turned.filter(ImageFilter.GaussianBlur(0.8)).convert("L")
    photo = Image.open(SAMPLES / "formats" / "photo_page1.jpg").convert("L")
    rows = (0, 200, photo.width, 800)
    assert photo.size == expected.size
    assert worst_block(expected.crop(rows), photo.crop(rows)) < MAX_BLOCK


OLD_WORDS = ("BOLÅN", "TECHNOVA", "SICKLA", "KISTA", "NACKA")


@pytest.mark.req("REQ-29")
def test_the_built_in_recipe_samples_hold_invented_words_only():
    for path in (ROOT / "src/adapters/recipes/builtin").glob("*/sample.json"):
        text = path.read_text(encoding="utf-8")
        assert not [w for w in OLD_WORDS if w in text], path.parent.name
