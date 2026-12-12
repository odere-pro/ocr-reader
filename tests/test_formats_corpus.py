"""Every format in tests/corpus is read correctly: model-free files match their truth, model-path files go through a
fake OCR, and the password-protected PDF gives a typed error."""

from __future__ import annotations

import csv
import io

import pytest

from adapters.readers import FileReader
from domain.errors import EncryptedFile, FileTooLarge, spec_for

from .corpus_files import CORPUS, truth
from .test_use_case import FakeOCR, req, service

MODEL_FREE = [
    "direction_tab.txt",
    "eurobank_debit_credit.csv",
    "fixed_width.txt",
    "hb_export.csv",
    "hb_export_utf16be.csv",
    "hb_export_utf16le.csv",
    "html_export.xls",
    "nordbank_latin1.csv",
    "statement.ods",
    "statement.xlsx",
    "statement_ole2.xls",
    "usbank_mdy.csv",
    "digital.pdf",
]
IMAGES = {
    "scan_150dpi.png": 1,
    "scan_150dpi.webp": 1,
    "scan_single.tiff": 1,
    "scan_multi.tiff": 2,
    "photo_800px.jpg": 1,
}
SCANNED_PDFS = ["scan_100dpi.pdf", "scan_150dpi.pdf", "scan_300dpi.pdf"]
NOT_ZOOMED = {"scan_multi.tiff", "photo_800px.jpg", "scan_100dpi.pdf"}
"""Below 120 dpi input_quality fails whatever the readings say, so no zoomed reading is made."""
KINDS = {
    "scan_150dpi.png": "image/png",
    "scan_150dpi.webp": "image/webp",
    "scan_single.tiff": "image/tiff",
    "scan_multi.tiff": "image/tiff",
    "statement_ole2.xls": "xls",
    "hb_export_utf16le.csv": "csv",
}


def read(name: str):
    return FileReader().read((CORPUS / name).read_bytes(), name)


def as_truth(result_csv: str, columns: list[str]) -> list[dict[str, str]]:
    return [{c: row[c] for c in columns} for row in csv.DictReader(io.StringIO(result_csv))]


def markdown(rows: list[dict[str, str]]) -> str:
    head = "| Reskontradatum | Text | Belopp | Saldo |\n|---|---|---:|---:|\n"
    return head + "".join(
        f"| {r['booking_date']} | {r['description']} | {r['amount']} | {r['balance']} |\n" for r in rows
    )


def ocr_script(rows: list[dict[str, str]], pages: int) -> list[str]:
    size = -(-len(rows) // pages)
    return [markdown(rows[i * size : (i + 1) * size]) for i in range(pages)]


def run_with_ocr(name: str, ocr: FakeOCR):
    svc, _, _ = service(ocr)
    return svc.parse(req(name, (CORPUS / name).read_bytes()))


@pytest.mark.req("REQ-02")
@pytest.mark.parametrize("name", MODEL_FREE)
def test_model_free_file_matches_truth_exactly(name: str) -> None:
    svc, _, _ = service()
    result = svc.parse(req(name, (CORPUS / name).read_bytes()))
    expected = truth(name)
    assert result.ok, result.metadata.error_code
    assert result.metadata.models.calls == 0
    assert as_truth(result.csv, list(expected[0])) == expected


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize(("name", "kind"), KINDS.items())
def test_routed_by_content_not_extension(name: str, kind: str) -> None:
    data = (CORPUS / name).read_bytes()
    result = FileReader().read(data, "upload.bin")
    assert kind in (result.mime, result.file_type)


@pytest.mark.req("REQ-02")
def test_ole2_xls_is_real_binary_read_by_calamine() -> None:
    data = (CORPUS / "statement_ole2.xls").read_bytes()
    assert data.startswith(b"\xd0\xcf\x11\xe0")
    result = read("statement_ole2.xls")
    assert result.file_type == "xls"
    assert len(result.document.tables[0].rows) == len(truth("statement_ole2.xls"))


@pytest.mark.req("REQ-02")
@pytest.mark.parametrize("name", ["hb_export_utf16le.csv", "hb_export_utf16be.csv"])
def test_utf16_csv_is_decoded_with_bom(name: str) -> None:
    result = read(name)
    assert (CORPUS / name).read_bytes()[:2] in (b"\xff\xfe", b"\xfe\xff")
    assert result.encoding is not None
    assert result.encoding.startswith("utf-16")
    assert result.delimiter == ";"
    assert result.document.tables[0].header[0] == "Reskontradatum"


@pytest.mark.req("REQ-05")
def test_multi_page_tiff_gives_one_page_per_frame() -> None:
    result = read("scan_multi.tiff")
    assert result.pages == 2
    assert [i.number for i in result.images] == [1, 2]
    assert all(i.image_png.startswith(b"\x89PNG") for i in result.images)


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("name", list(IMAGES))
def test_image_goes_to_ocr_one_call_per_frame(name: str) -> None:
    """A frame costs one read, then 2 zoomed bands (none below 120 dpi). Each call reads its own page."""
    rows = truth(name)
    per_page = 1 if name in NOT_ZOOMED else 3
    script = [md for md in ocr_script(rows, IMAGES[name]) for _ in range(per_page)]
    ocr = FakeOCR(script)
    result = run_with_ocr(name, ocr)
    assert [c[0] for c in ocr.calls] == [n for n in range(1, IMAGES[name] + 1) for _ in range(per_page)]
    assert as_truth(result.csv, ["booking_date", "description", "amount", "balance"]) == [
        {k: r[k] for k in ("booking_date", "description", "amount", "balance")} for r in rows
    ]


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("name", SCANNED_PDFS)
def test_scanned_pdf_has_no_text_layer_and_goes_to_ocr(name: str) -> None:
    """The calls are the read and its zoomed reading (one band, because the test reader reads at 72
    dpi); none below 120 dpi.
    """
    result = read(name)
    assert [bool(i.text_layer) for i in result.images] == [False]
    ocr = FakeOCR(ocr_script(truth(name), 1))
    run_with_ocr(name, ocr)
    assert [c[0] for c in ocr.calls] == ([1] if name in NOT_ZOOMED else [1, 1])


@pytest.mark.req("REQ-05")
def test_mixed_pdf_digital_page_uses_text_layer_and_scanned_page_goes_to_ocr() -> None:
    """Only the scanned page goes to the model, and it is read twice (ocr_cross_read)."""
    name = "mixed_digital_scan.pdf"
    result = read(name)
    assert [bool(i.text_layer) for i in result.images] == [True, False]
    rows = truth(name)
    first = run_with_ocr(name, FakeOCR(["| Reskontradatum | Text | Belopp | Saldo |\n|---|---|---:|---:|\n"]))
    on_text_layer = [t for t in first.report.transactions if t.source_page == 1]
    assert on_text_layer
    ocr = FakeOCR([markdown(rows[len(on_text_layer) :])])
    second = run_with_ocr(name, ocr)
    assert [c[0] for c in ocr.calls] == [2, 2]
    assert {t.source_page: t.extraction_method for t in second.report.transactions}.get(1) == "text"
    assert as_truth(second.csv, ["booking_date", "description", "amount", "balance"]) == [
        {k: r[k] for k in ("booking_date", "description", "amount", "balance")} for r in rows
    ]


@pytest.mark.req("REQ-13")
def test_encrypted_pdf_gives_typed_error_that_maps_to_422() -> None:
    data = (CORPUS / "protected.pdf").read_bytes()
    with pytest.raises(EncryptedFile) as caught:
        FileReader().read(data, "protected.pdf")
    assert caught.value.code == "encrypted_file"
    assert caught.value.spec.http_status == 422
    assert "password" in caught.value.spec.hint
    assert spec_for("encrypted_file").exit_code == 3
    svc, _, _ = service()
    result = svc.parse(req("protected.pdf", data))
    assert not result.ok
    assert result.metadata.error_code == "encrypted_file"


@pytest.mark.req("REQ-06")
def test_multi_frame_tiff_honours_max_pages_and_pages():
    data = (CORPUS / "scan_multi.tiff").read_bytes()
    with pytest.raises(FileTooLarge, match="frames"):
        FileReader(max_pages=1).read(data, "m.tiff")
    with pytest.raises(FileTooLarge, match="frames"):
        FileReader(max_pages=1).read(data, "m.tiff", preview=True)
    second = FileReader().read(data, "m.tiff", pages="2")
    assert [p.number for p in second.images] == [2]
    assert second.pages == 2
    assert second.images[0].image_png
    assert [p.number for p in FileReader().read(data, "m.tiff", pages="1", preview=True).images] == [1]
