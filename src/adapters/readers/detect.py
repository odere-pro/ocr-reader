"""Decide the file type from its bytes (magic numbers first, the extension only as a tie-breaker).

``MAX_UNZIPPED`` and ``MAX_ZIP_RATIO`` (uncompressed over compressed) guard against zip bombs in xlsx and ods.
The sniff routes bank formats by content and never by extension. None of them needs the model. Some banks
export an HTML table with the name ``.xls``. An encrypted entry, exotic compression or a damaged member makes
the archive unreadable.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import PurePath

from adapters.readers import camt053, mt940, ofx, spreadsheetml
from domain.errors import UnsupportedFile

MAX_UNZIPPED = 100 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_RATIO = 100


IMAGE_MAGIC = {
    b"\x89PNG": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"II*\x00": "image/tiff",
    b"MM\x00*": "image/tiff",
    b"GIF8": "image/gif",
    b"BM": "image/bmp",
}
HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"heif", b"mif1", b"msf1"}


def sniff(data: bytes, filename: str) -> tuple[str, str | None]:
    """Return (file_type, mime). file_type: pdf, image, xlsx, xlsb, xls, ods, spreadsheetml, html, csv, txt,
    camt053, ofx, mt940."""
    found = _sniff_magic(data)
    if found is not None:
        return found
    if b"\x00" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise UnsupportedFile(f"{filename}: binary file of unknown type")
    return _sniff_text(data, filename)


def _sniff_magic(data: bytes) -> tuple[str, str] | None:
    """Binary containers recognised by their leading bytes; None when none matches."""
    head = data[:16]
    if head.startswith(b"%PDF"):
        return "pdf", "application/pdf"
    for magic, mime in IMAGE_MAGIC.items():
        if head.startswith(magic):
            return "image", mime
    if head[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image", "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in HEIF_BRANDS:
        return "image", "image/heic"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "xls", "application/vnd.ms-excel"
    if head.startswith(b"PK\x03\x04"):
        return _sniff_zip(data)
    return None


def _sniff_text(data: bytes, filename: str) -> tuple[str, str]:
    if camt053.sniff(data):
        return "camt053", "application/xml"
    if ofx.sniff(data):
        return "ofx", "application/x-ofx"
    if mt940.sniff(data):
        return "mt940", "text/plain"
    lower = camt053.sniff_head(data)
    if spreadsheetml.sniff(lower):
        return "spreadsheetml", "application/xml"
    if b"<html" in lower or b"<table" in lower:
        return "html", "text/html"
    ext = PurePath(filename).suffix.lower()
    return ("txt", "text/plain") if ext in (".txt", ".prn", ".asc") else ("csv", "text/csv")


def _sniff_zip(data: bytes) -> tuple[str, str]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError) as exc:
        raise UnsupportedFile("corrupt zip container") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise UnsupportedFile("archive has too many entries (possible zip bomb)")
        total = sum(i.file_size for i in infos)
        if total > MAX_UNZIPPED or total > MAX_ZIP_RATIO * max(len(data), 1):
            raise UnsupportedFile("archive expands too much (possible zip bomb)")
        names = set(zf.namelist())
        if "xl/workbook.xml" in names:
            return "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if "xl/workbook.bin" in names:
            return "xlsb", "application/vnd.ms-excel.sheet.binary.macroEnabled.12"
        if "mimetype" in names:
            try:
                mime = zf.read("mimetype").decode("ascii", "ignore").strip()
            except (RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError, OSError) as exc:
                raise UnsupportedFile(f"unreadable zip entry ({type(exc).__name__})") from exc
            if mime == "application/vnd.oasis.opendocument.spreadsheet":
                return "ods", mime
    raise UnsupportedFile("zip file is not a spreadsheet")
