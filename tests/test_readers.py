# pii-scan: synthetic
"""Readers + domain on every non-OCR format: exact match with ground truth, no model involved (golden tests)."""

from __future__ import annotations

import io
import sys
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image

from adapters.readers import FileReader
from adapters.readers.detect import sniff
from adapters.readers.text import decode, detect_delimiter
from application.ports import ReadResult
from domain.errors import EmptyFile, FileTooLarge, UnsupportedFile
from domain.mapping import alias_mapping, apply_mapping
from domain.normalise import Normalised, normalise

from .corpus_files import corpus_file, truth

TEXT_FILES = [
    "hb_export.csv", "nordbank_latin1.csv", "eurobank_debit_credit.csv", "usbank_mdy.csv", "direction_tab.txt",
    "fixed_width.txt", "html_export.xls", "statement.xlsx", "statement.ods",
]  # fmt: skip


def run(name: str, data: bytes) -> tuple[list[dict[str, str]], Normalised, ReadResult]:
    read = FileReader().read(data, name)
    tables = read.document.tables
    assert tables, f"{name}: no table found"
    mapping = alias_mapping(tables[0].header)
    assert mapping is not None, f"{name}: header {tables[0].header} not mapped"
    n = normalise(apply_mapping(tables, mapping).rows, mapping, default_currency="SEK")
    got = [
        {
            "booking_date": t.booking_date.isoformat(),
            "value_date": t.value_date.isoformat() if t.value_date else "",
            "description": t.description,
            "amount": f"{t.amount:.2f}",
            "currency": t.currency or "",
            "balance": f"{t.balance:.2f}" if t.balance is not None else "",
            "reference": t.reference or "",
        }
        for t in n.transactions
    ]
    return got, n, read


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize("name", TEXT_FILES)
def test_golden_formats_match_ground_truth(name):
    got, n, _read = run(*corpus_file(name))
    expected = truth(name)
    assert [{c: g[c] for c in expected[0]} for g in got] == expected
    assert n.parse_errors == []
    assert n.balance_check.breaks == 0


@pytest.mark.req("REQ-01")
def test_newest_first_export_is_written_oldest_first():
    _, n, _ = run(*corpus_file("nordbank_latin1.csv"))
    assert n.info.source_order == "descending"
    assert n.transactions[0].booking_date.isoformat() == truth("nordbank_latin1.csv")[0]["booking_date"]


@pytest.mark.req("REQ-01")
def test_extra_columns_kept_from_xlsx_and_preamble_is_text():
    _got, n, read = run(*corpus_file("statement.xlsx"))
    assert n.transactions[0].extra == {"Verifikationsnr": "V100001"}
    page = read.document.pages[0]
    assert "IBAN SE00 TEST 0000 0123 4567 89" in page.text
    assert page.name == "Transaktioner"
    assert n.transactions[0].source_row == 7  # header on row 6 of the sheet


@pytest.mark.req("REQ-01")
def test_reader_metadata_for_csv_variants():
    _, _, read = run(*corpus_file("nordbank_latin1.csv"))
    assert (read.file_type, read.encoding, read.delimiter) == ("csv", "cp1252", ";")
    _, _, read = run(*corpus_file("fixed_width.txt"))
    assert (read.file_type, read.delimiter) == ("txt", None)
    _, _, read = run(*corpus_file("direction_tab.txt"))
    assert (read.encoding, read.delimiter) == ("utf-8-sig", "\t")


# ------------------------------------------------------------------ detection and errors


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize(
    ("data", "name", "expected"),
    [
        (b"%PDF-1.7\n...", "x.bin", "pdf"),
        (_png(), "x", "image"),
        (b"\xff\xd8\xff\xe0rest", "photo", "image"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "x", "image"),
        (b"\x00\x00\x00\x18ftypheic\x00\x00", "x", "image"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "x", "xls"),
        (b"<html><table><tr><td>1</td></tr></table>", "a.xls", "html"),
        (b"a;b\n1;2\n", "a.csv", "csv"),
        (b"plain text", "notes.txt", "txt"),
    ],
)
def test_sniff(data, name, expected):
    assert sniff(data, name)[0] == expected


def _swapped(name: str) -> tuple[bytes, str]:
    fname, data = corpus_file(name)
    return data, fname


@pytest.mark.req("REQ-01")
def test_sniff_zip_spreadsheets_and_guards():
    assert sniff(*_swapped("statement.xlsx"))[0] == "xlsx"
    assert sniff(*_swapped("statement.ods"))[0] == "ods"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "hi")
    with pytest.raises(UnsupportedFile, match="not a spreadsheet"):
        sniff(buf.getvalue(), "a.zip")
    with pytest.raises(UnsupportedFile, match="corrupt"):
        sniff(b"PK\x03\x04garbage", "a.xlsx")
    with pytest.raises(UnsupportedFile, match="binary"):
        sniff(b"\x01\x00\x02\x00\x03", "blob")


@pytest.mark.req("REQ-01")
def test_reader_errors():
    reader = FileReader(max_bytes=10)
    with pytest.raises(EmptyFile):
        reader.read(b"", "a.csv")
    with pytest.raises(FileTooLarge):
        reader.read(b"x" * 11, "a.csv")
    with pytest.raises(UnsupportedFile, match="cannot read as xlsx"):
        FileReader().read(_broken_xlsx(), "broken.xlsx")


def _ods_with_mimetype_flags(*, encrypted: bool = False, compress_type: int | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        if encrypted:
            zf.filelist[0].flag_bits |= 0x1
    data = bytearray(buf.getvalue())
    if compress_type is not None:  # patch the method in the local header and the central directory
        for sig, off in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
            i = bytes(data).find(sig)
            data[i + off : i + off + 2] = compress_type.to_bytes(2, "little")
    return bytes(data)


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize("kwargs", [{"encrypted": True}, {"compress_type": 99}])
def test_exotic_zip_entry_is_unsupported_file(kwargs):
    data = _ods_with_mimetype_flags(**kwargs)
    with pytest.raises(UnsupportedFile):
        sniff(data, "a.ods")
    with pytest.raises(UnsupportedFile):  # the reader path used by both inspect and parse
        FileReader().read(data, "a.ods")


def _broken_xlsx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", "<not-xml")
    return buf.getvalue()


@pytest.mark.req("REQ-01")
def test_image_pages_and_multiframe_tiff():
    read = FileReader().read(_png(), "scan.png")
    assert read.file_type == "image"
    assert len(read.images) == 1
    assert read.document.pages == []
    buf = io.BytesIO()
    frames = [Image.new("RGB", (30, 20), c) for c in ("white", "gray")]
    frames[0].save(buf, format="TIFF", save_all=True, append_images=frames[1:])
    read = FileReader().read(buf.getvalue(), "scan.tiff")
    assert [p.number for p in read.images] == [1, 2]


@pytest.mark.req("REQ-01")
def test_pdf_pages_for_ocr(digital_pdf):
    read = FileReader(dpi=72).read(digital_pdf.read_bytes(), digital_pdf.name)
    assert read.file_type == "pdf"
    assert read.pages == 1
    assert "12,345" in read.images[0].text_layer
    again = FileReader().render_page(digital_pdf.read_bytes(), "x.pdf", 1, dpi=100)
    assert again is not None
    assert again.image_png.startswith(b"\x89PNG")
    assert FileReader().render_page(b"a;b\n1;2\n", "x.csv", 1, dpi=100) is None


@pytest.mark.req("REQ-01")
def test_csv_without_table_reports_warning():
    read = FileReader().read(b"just;some\nwords;here\n", "notes.csv")
    assert read.document.tables == []
    assert "no transaction table" in read.document.pages[0].warnings[0]


@pytest.mark.req("REQ-01")
def test_decode_cp1251_cyrillic_csv():
    raw = "Дата;Описание;Сумма\n2026-01-05;Оплата картой Магазин;-120,50\n".encode("cp1251")
    text, encoding = decode(raw)
    assert encoding == "cp1251"
    assert "Описание" in text
    assert detect_delimiter(text) == ";"


@pytest.mark.req("REQ-01")
def test_decode_and_delimiters():
    assert decode("Å;Ö".encode("utf-16"))[0] == "Å;Ö"
    assert decode("Åke;Öst".encode("cp1252")) == ("Åke;Öst", "cp1252")
    assert detect_delimiter("a|b|c\n1|2|3\n") == "|"
    assert detect_delimiter('date,text,amount\n2026-01-01,"A, B","1,234.50"\n') == ","
    assert detect_delimiter("2026-01-01  ICA  -12,50  100,00\n2026-01-02  LIDL  -1,00  99,00\n") is None


# ------------------------------------------------------------------ digital PDFs: text-layer tables, no model


@pytest.mark.req("REQ-01")
def test_digital_pdf_reads_exactly_from_text_layer():
    name, pdf = corpus_file("digital.pdf")
    read = FileReader(dpi=72).read(pdf, name)
    tables = [t for img in read.images for t in img.tables]
    assert tables, "no table rebuilt from the text layer"
    mapping = alias_mapping(tables[0].header)
    assert mapping is not None
    n = normalise(apply_mapping(tables, mapping).rows, mapping, default_currency="SEK")
    cols = ("booking_date", "description", "amount", "balance")
    expected = [{c: r[c] for c in cols} for r in truth(name)]
    got = [{"booking_date": t.booking_date.isoformat(), "description": t.description, "amount": f"{t.amount:.2f}",
            "balance": f"{t.balance:.2f}"} for t in n.transactions]  # fmt: skip
    assert got == expected
    assert n.balance_check.breaks == 0
    assert n.parse_errors == []
    assert n.opening_balance == Decimal(expected[0]["balance"]) - Decimal(expected[0]["amount"])


@pytest.mark.req("REQ-01")
def test_layout_helpers_split_and_filter():
    from adapters.readers.pdf_layout import Cell, _horizontal, _split_at_columns, _split_header

    merged = Cell("Saldo Meddelande", 10, 90, [("Saldo", 10, 30), ("Meddelande", 37, 90)])
    assert [c.text for c in _split_header([merged])] == ["Saldo", "Meddelande"]
    header = [Cell("Transaktionsdatum", 0, 70), Cell("Text", 80, 95), Cell("Belopp", 200, 230)]
    cell = Cell("2026-10-04 BAR", 0, 120, [("2026-10-04", 0, 45), ("BAR", 80, 95)])
    assert [c.text for c in _split_at_columns(cell, header)] == ["2026-10-04", "BAR"]
    amount = Cell("-21 304,16", 180, 230, [("-21", 180, 195), ("304,16", 199, 230)])
    assert [c.text for c in _split_at_columns(amount, header)] == ["-21 304,16"]  # thousands group stays
    assert _horizontal({"matrix": (1, 0, 0, 1)})
    assert not _horizontal({"matrix": (0.87, 0.5, -0.5, 0.87)})


@pytest.mark.req("REQ-01")
def test_cell_text_drops_float_tails():
    from adapters.readers.sheets import cell_text

    assert cell_text(199.90000000000003) == "199.9"
    assert cell_text(1e-05) == "0.00001"
    assert cell_text(100.0) == "100"
    assert cell_text(-0.0) == "0"


@pytest.mark.req("REQ-01")
def test_sniff_zip_entry_count_and_ratio_caps():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(2001):
            zf.writestr(f"f{i}.txt", "x")
    with pytest.raises(UnsupportedFile, match="too many entries"):
        sniff(buf.getvalue(), "a.xlsx")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", b"0" * 20_000_000)
    with pytest.raises(UnsupportedFile, match="expands too much"):
        sniff(buf.getvalue(), "a.xlsx")


@pytest.mark.req("REQ-01")
def test_image_pixel_cap_is_40m():
    from adapters.readers import images

    assert images.MAX_PIXELS == 40_000_000
    images.to_png(_png())
    assert Image.MAX_IMAGE_PIXELS == 40_000_000


@pytest.mark.req("REQ-01")
def test_frame_side_caps_pixels_and_closes_the_image(monkeypatch):
    from adapters.readers import _frame_side

    buf = io.BytesIO()
    Image.new("RGB", (30, 20)).save(buf, "TIFF", save_all=True, append_images=[Image.new("RGB", (10, 50))])
    opened = []
    real_open = Image.open

    def spy(fp):
        cap, img = Image.MAX_IMAGE_PIXELS, real_open(fp)
        opened.append((cap, img))
        return img

    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 40_000_001)
    monkeypatch.setattr(Image, "open", spy)
    assert [_frame_side(buf.getvalue(), n) for n in (1, 2, 3)] == [30, 50, 0]
    assert [cap for cap, _ in opened] == [40_000_000] * 3
    assert all(img.fp is None or img.fp.closed for _, img in opened)


@pytest.mark.req("REQ-01")
def test_sniff_zip_total_uncompressed_cap_is_100mb():
    # Stored (ratio ~1) so only the absolute total-size cap can reject it.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("xl/workbook.xml", b"0" * (101 * 1024 * 1024))
    with pytest.raises(UnsupportedFile, match="expands too much"):
        sniff(buf.getvalue(), "a.xlsx")


# ------------------------------------------------------------------ Content routing, fixed-width, BOM

CAMT_XML = (
    b'<?xml version="1.0"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt>'
    b'<Ntry><NtryRef>R1</NtryRef><Amt Ccy="SEK">10.00</Amt><CdtDbtInd>CRDT</CdtDbtInd>'
    b"<BookgDt><Dt>2024-03-01</Dt></BookgDt><ValDt><Dt>2024-03-01</Dt></ValDt>"
    b"<NtryDtls><TxDtls><RmtInf><Ustrd>Salary</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>"
    b"</Stmt></BkToCstmrStmt></Document>"
)
OFX_SGML = (
    b"OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\n\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>SEK<BANKTRANLIST>"
    b"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20240302<TRNAMT>-5.00<FITID>1<NAME>ICA</STMTTRN></BANKTRANLIST>"
    b"</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"
)
MT940_TXT = (
    b":20:STMT1\r\n:25:SE3550000000054910000003\r\n:28C:1/1\r\n:60F:C240101SEK1000,00\r\n"
    b":61:2401020102D250,50NTRFNONREF\r\n:86:ICA KVANTUM SOLLENTUNA\r\n:62F:C240102SEK749,50\r\n"
)


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize(
    ("data", "kind"),
    [(CAMT_XML, "camt053"), (OFX_SGML, "ofx"), (b"\xef\xbb\xbf\n" + CAMT_XML, "camt053"), (MT940_TXT, "mt940")],
)
def test_sniff_routes_bank_formats_by_content_not_extension(data, kind):
    assert sniff(data, "statement.csv")[0] == kind
    assert sniff(data, "statement.xls")[0] == kind


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize(("data", "kind"), [(CAMT_XML, "camt053"), (OFX_SGML, "ofx"), (MT940_TXT, "mt940")])
def test_bank_formats_read_without_model_into_tables(data, kind):
    read = FileReader().read(data, "export.txt")
    assert read.file_type == kind
    [table] = read.document.tables
    if kind == "mt940":  # Dateless opening/closing balance rows frame the entry rows
        rows = [list(r) for r in table.rows]
        assert rows[0] == ["", "", "Opening balance", "", "1000.00", "", ""]
        assert rows[1:-1] == [["2024-01-02", "2024-01-02", "ICA KVANTUM SOLLENTUNA", "-250.50", "", "", ""]]
        assert rows[-1] == ["", "", "Closing balance", "", "749.50", "", ""]
    else:
        assert len(table.rows) == 1
    assert not read.images


@pytest.mark.req("REQ-01")
def test_ordinary_csv_and_txt_not_misrouted():
    assert sniff(b"a;b\n1;2\n", "a.csv")[0] == "csv"
    assert sniff(b":20: note\n", "n.txt")[0] == "txt"


@pytest.mark.req("REQ-01")
def test_fixed_width_single_spaces_never_split_and_minority_overrun_stays_whole():
    from adapters.readers.text import read_fixed_width

    rows = [
        f"2026-09-{d:02d}  ICA KVANTUM SOLLENTUNA  {a:>9}"
        for d, a in zip(range(1, 11), range(100, 1100, 100), strict=False)
    ]
    rows[3] = "2026-09-04  ICA KVANTUM SOLLENTUNA CENTRUM AB  400"  # overruns the shared gap: 1 of 10 lines
    grid = read_fixed_width("\n".join(["Konto 1  2  3", *rows]))
    data = [r for r in grid if r[0].startswith("2026")]
    assert all(len(r) == 3 for r in data)
    assert data[0][1] == "ICA KVANTUM SOLLENTUNA"
    assert data[3][1] == "ICA KVANTUM SOLLENTUNA CENTRUM AB"
    assert data[3][2] == "400"


@pytest.mark.req("REQ-01")
def test_fixed_width_one_space_valley_never_splits():
    from adapters.readers.text import read_fixed_width

    lines = [f"2026-09-0{d}  ICA NARA {d} TESTA   {d}" for d in range(1, 6)]
    assert all(len(r) == 3 for r in read_fixed_width("\n".join(lines)))  # date | text | amount, no split at "ICA NARA"


@pytest.mark.req("REQ-01")
def test_decode_bom_first_and_fallbacks():
    assert decode(b"\xef\xbb\xbfAke;1") == ("Ake;1", "utf-8-sig")
    assert decode("Åke;1".encode("utf-16-le").join([b"\xff\xfe", b""])) == ("Åke;1", "utf-16")
    assert decode("Åke".encode("utf-16-be").join([b"\xfe\xff", b""])) == ("Åke", "utf-16")
    assert decode("Blå;Öl\n".encode("cp1252")) == ("Blå;Öl\n", "cp1252")
    assert decode(b"caf\xe9 \x81\n")[0].startswith("caf")  # cp1252-undefined byte: latin-1 fallback, never raises


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize("name", ["statement.xlsx", "statement.ods"])
def test_spreadsheet_readers_use_calamine_not_openpyxl_xlrd_odfpy(name, monkeypatch):
    for mod in ("openpyxl", "xlrd", "odf", "odf.opendocument"):
        monkeypatch.setitem(sys.modules, mod, None)
    got, _n, _ = run(*corpus_file(name))
    expected = truth(name)
    assert [{c: g[c] for c in expected[0]} for g in got] == expected


def _biff8_xls(rows: list[list[object]]) -> bytes:
    """Minimal real BIFF8 workbook in an OLE2 container (no xls writer is installed)."""
    import struct

    def rec(rid: int, body: bytes) -> bytes:
        return struct.pack("<HH", rid, len(body)) + body

    bof = lambda kind: rec(0x0809, struct.pack("<HHHHII", 0x0600, kind, 0x0DBB, 0x07CC, 0, 0x0600))  # noqa: E731
    name = b"Sheet1"
    sheet = bof(0x0010) + rec(0x0200, struct.pack("<IIHHH", 0, len(rows), 0, max(map(len, rows)), 0))
    sst: list[str] = []
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            if isinstance(v, str):
                sheet += rec(0x00FD, struct.pack("<HHHI", r, c, 0, len(sst)))  # LABELSST
                sst.append(v)
            else:
                sheet += rec(0x0203, struct.pack("<HHHd", r, c, 0, float(v)))  # type: ignore[arg-type]
    sheet += rec(0x000A, b"")
    sst_rec = rec(
        0x00FC,
        struct.pack("<II", len(sst), len(sst))
        + b"".join(struct.pack("<HB", len(v), 1) + v.encode("utf-16-le") for v in sst),
    )
    head_len = len(bof(0x0005)) + 6 + 4 + len(rec(0x0085, b"\0" * (8 + len(name)))) + len(sst_rec) + 4
    stream = (
        bof(0x0005)
        + rec(0x0042, struct.pack("<H", 1200))
        + rec(0x0085, struct.pack("<IBBBB", head_len, 0, 0, len(name), 0) + name)
        + sst_rec
        + rec(0x000A, b"")
        + sheet
    )
    stream = stream.ljust(4096, b"\0")  # >= 4096 bytes: stored in regular sectors, no mini stream
    n = len(stream) // 512  # data sectors 2..n+1; sector 0 = FAT, sector 1 = directory
    fat = [0xFFFFFFFD, 0xFFFFFFFE] + [i + 1 for i in range(2, n + 1)] + [0xFFFFFFFE]
    fat_sec = struct.pack("<128I", *(fat + [0xFFFFFFFF] * (128 - len(fat))))

    def entry(nm: str, kind: int, left: int, right: int, child: int, start: int, size: int) -> bytes:
        raw = nm.encode("utf-16-le") + b"\0\0"
        return (
            raw.ljust(64, b"\0")
            + struct.pack("<HBBIII", len(raw), kind, 1, left, right, child)
            + b"\0" * 16
            + b"\0" * 4
            + b"\0" * 16
            + struct.pack("<IQ", start, size)[:12]
            + b"\0" * 4
        )[:128]

    nil = 0xFFFFFFFF
    dir_sec = (
        entry("Root Entry", 5, nil, nil, 1, 0xFFFFFFFE, 0)
        + entry("Workbook", 2, nil, nil, nil, 2, len(stream))
        + b"\0" * 256
    )
    header = (
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        + b"\0" * 16
        + struct.pack("<HHHHHHIIIIIIII", 0x3E, 3, 0xFFFE, 9, 6, 0, 0, 0, 1, 1, 0, 4096, 0xFFFFFFFE, 0)
        + struct.pack("<II", 0xFFFFFFFE, 0)
        + struct.pack("<109I", 0, *([nil] * 108))
    )
    return header.ljust(512, b"\0") + fat_sec + dir_sec + stream


@pytest.mark.req("REQ-01")
def test_binary_biff_xls_is_read_by_calamine():
    data = _biff8_xls([["Date", "Amount"], ["2024-01-02", 199.9], ["2024-01-03", -5]])
    assert data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    from adapters.readers.sheets import read_xls

    ((name, grid),) = read_xls(data)
    assert name == "Sheet1"
    assert grid == [["Date", "Amount"], ["2024-01-02", "199.9"], ["2024-01-03", "-5"]]


@pytest.mark.req("REQ-01")
def test_sheet_read_is_capped_inside_calamine_not_after(monkeypatch):
    import python_calamine

    from adapters.readers import sheets

    seen: list[dict[str, object]] = []
    real = python_calamine.CalamineWorkbook

    class Sheet:
        def __init__(self, inner):
            self.inner = inner

        def to_python(self, **kw):
            seen.append(kw)
            return self.inner.to_python(**kw)

    class Book:
        def __init__(self, inner):
            self.inner = inner
            self.sheet_names = inner.sheet_names

        @classmethod
        def from_filelike(cls, f):
            return cls(real.from_filelike(f))

        def get_sheet_by_name(self, n):
            return Sheet(self.inner.get_sheet_by_name(n))

    monkeypatch.setattr(python_calamine, "CalamineWorkbook", Book)
    monkeypatch.setattr(sheets, "MAX_ROWS", 3)
    _name, data = corpus_file("statement.xlsx")
    ((_n, grid),) = sheets.read_xlsx(data)
    assert len(grid) == 3
    assert seen
    assert all(kw.get("nrows") == 3 for kw in seen)


def _utf16(data: bytes, order: str) -> bytes:
    bom = b"\xff\xfe" if order == "le" else b"\xfe\xff"
    return bom + data.decode().encode(f"utf-16-{order}")


@pytest.mark.req("REQ-01")
@pytest.mark.parametrize("order", ["le", "be"])
def test_sniff_utf16_camt_and_html(order):
    camt = _utf16(CAMT_XML.replace(b"UTF-8", b"UTF-16"), order)
    assert sniff(camt, "statement.csv")[0] == "camt053"
    html = _utf16(b"\n <HTML><TABLE><tr><td>1</td></tr></TABLE>", order)
    assert sniff(html, "a.xls")[0] == "html"
    read = FileReader().read(camt, "statement.txt")
    assert read.file_type == "camt053"


# ---------------------------------------------------------------- xlsb, SpreadsheetML and page ceiling

SPREADSHEETML = (
    '<?xml version="1.0"?>\n<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
    'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">'
    '<Worksheet ss:Name="Statement"><Table>'
    '<Row><Cell><Data ss:Type="String">Date</Data></Cell><Cell><Data ss:Type="String">Text</Data></Cell>'
    '<Cell><Data ss:Type="String">Amount</Data></Cell></Row>'
    '<Row><Cell><Data ss:Type="String">2026-01-02</Data></Cell><Cell><Data ss:Type="String">ICA</Data></Cell>'
    '<Cell><Data ss:Type="Number">-12.5</Data></Cell></Row>'
    '<Row><Cell><Data ss:Type="String">2026-01-03</Data></Cell><Cell ss:Index="3">'
    '<Data ss:Type="Number">7</Data></Cell></Row>'
    "</Table></Worksheet></Workbook>"
)  # fmt: skip


@pytest.mark.req("REQ-01")
def test_xlsb_zip_is_routed_to_calamine():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.bin", b"\x00")
    file_type, mime = sniff(buf.getvalue(), "s.xlsb")
    assert file_type == "xlsb"
    assert mime is not None
    assert "binary" in mime


@pytest.mark.req("REQ-01")
def test_spreadsheetml_2003_is_sniffed_and_read_without_model():
    data = SPREADSHEETML.encode()
    assert sniff(data, "export.xls")[0] == "spreadsheetml"
    read = FileReader().read(data, "export.xls")
    assert read.sheets == ["Statement"]
    [table] = read.document.tables
    assert table.header == ["Date", "Text", "Amount"]
    assert table.rows == [["2026-01-02", "ICA", "-12.5"], ["2026-01-03", "", "7"]]


@pytest.mark.req("REQ-01")
def test_spreadsheetml_rejects_entities():
    evil = SPREADSHEETML.replace("<Workbook", '<!DOCTYPE x [<!ENTITY a "b">]><Workbook', 1)
    with pytest.raises(UnsupportedFile):
        FileReader().read(evil.encode(), "evil.xls")


def _blank_pdf(pages: int, size: tuple[int, int] = (200, 200)) -> bytes:
    name = "blank_3pages.pdf" if pages == 3 else "blank_wide.pdf"
    assert (pages, size) in {(3, (200, 200)), (1, (1500, 700))}, "only the committed variants exist in tests/pdf"
    return (Path(__file__).parent / "pdf" / name).read_bytes()


@pytest.mark.req("REQ-01")
def test_pdf_page_ceiling_raises_file_too_large():
    data = _blank_pdf(3)
    with pytest.raises(FileTooLarge, match="pages"):
        FileReader(max_pages=2).read(data, "big.pdf")
    assert FileReader(max_pages=3).read(data, "ok.pdf").pages == 3


@pytest.mark.req("REQ-01")
def test_sharp_retry_render_is_capped_at_2600_px():
    data = _blank_pdf(1, size=(1500, 700))  # 20.8 in: 300 dpi would be 6250 px; wide, so the pixel budget allows 2600
    page = FileReader().render_page(data, "x.pdf", 1, dpi=300)
    assert page is not None
    with Image.open(io.BytesIO(page.image_png)) as img:
        assert max(img.size) == 2600
