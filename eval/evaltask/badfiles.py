from __future__ import annotations

import random
import struct
import zlib
from datetime import date, timedelta

SIDE = 16


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(rng: random.Random) -> bytes:
    raw = b"".join(b"\x00" + bytes(rng.randrange(256) for _ in range(SIDE)) for _ in range(SIDE))
    header = struct.pack(">IIBBBBB", SIDE, SIDE, 8, 0, 0, 0, 0)
    body = _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def _hex(rng: random.Random, size: int) -> str:
    return bytes(rng.randrange(256) for _ in range(size)).hex()


def _pdf(objects: list[str], trailer_extra: str, doc_id: str) -> bytes:
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("ascii")
    xref = len(out)
    rows = "".join(f"{o:010d} 00000 n \n" for o in offsets)
    trailer = f"<</Size {len(objects) + 1}/Root 1 0 R{trailer_extra}/ID[<{doc_id}><{doc_id}>]>>"
    tail = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{rows}trailer\n{trailer}\nstartxref\n{xref}\n%%EOF\n"
    return out + tail.encode("ascii")


PAGE_OBJECTS = [
    "<</Type/Catalog/Pages 2 0 R>>",
    "<</Type/Pages/Kids[3 0 R]/Count 1>>",
    "<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>",
]


def encrypted_pdf(rng: random.Random) -> bytes:
    lock = f"<</Filter/Standard/V 1/R 2/O <{_hex(rng, 32)}>/U <{_hex(rng, 32)}>/P -44>>"
    return _pdf([*PAGE_OBJECTS, lock], "/Encrypt 4 0 R", _hex(rng, 16))


def truncated_pdf(rng: random.Random) -> bytes:
    page = f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {rng.randrange(200, 600)} 200]>>"
    whole = _pdf([*PAGE_OBJECTS[:2], page], "", _hex(rng, 16))
    return whole[: len(whole) // 2]


def no_table_txt(rng: random.Random) -> bytes:
    day = date(2026, 1, 1) + timedelta(days=rng.randrange(365))
    return f"Statement of {day.isoformat()}\nNo entries were booked in this period.\n".encode("ascii")


def csv_named_pdf(rng: random.Random) -> bytes:
    day = date(2026, 1, 1) + timedelta(days=rng.randrange(365))
    cents = rng.randrange(100, 100_000)
    return f"booking_date;amount\n{day.isoformat()};-{cents // 100}.{cents % 100:02d}\n".encode("ascii")


def bad_files(rng: random.Random) -> dict[str, bytes]:
    image = png(rng)
    return {
        "empty.csv": b"",
        "encrypted.pdf": encrypted_pdf(rng),
        "truncated.png": image[: len(image) // 2],
        "csv_named.pdf": csv_named_pdf(rng),
        "truncated.pdf": truncated_pdf(rng),
        "no_table.txt": no_table_txt(rng),
    }
