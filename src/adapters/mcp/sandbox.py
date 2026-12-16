from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from domain.kernel.errors import FileTooLarge, InvalidRequest


class PathSandbox:
    def __init__(self, roots: Iterable[Path | str]) -> None:
        resolved: list[Path] = []
        for root in roots:
            try:
                path = Path(root).expanduser().resolve(strict=True)
            except OSError as exc:
                raise InvalidRequest(f"allowed root {str(root)!r} does not exist") from exc
            if not path.is_dir():
                raise InvalidRequest(f"allowed root {str(root)!r} is not a directory")
            resolved.append(path)
        self.roots = tuple(resolved)

    def resolve(self, raw: str) -> Path:
        if not self.roots:
            raise InvalidRequest("file_path is disabled: no allowed_roots are configured; send content_base64 instead")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self.roots[0] / path
        try:
            real = path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise InvalidRequest("file not found or not readable inside the allowed roots") from exc
        if not any(real.is_relative_to(root) for root in self.roots):
            raise InvalidRequest("path is outside the allowed roots")
        if not real.is_file():
            raise InvalidRequest("path is not a regular file")
        return real

    def read(self, raw: str, max_bytes: int) -> tuple[bytes, str]:
        real = self.resolve(raw)
        try:
            with real.open("rb") as fh:
                if os.fstat(fh.fileno()).st_size > max_bytes:
                    raise FileTooLarge(f"file is over the limit of {max_bytes} bytes")
                data = fh.read(max_bytes + 1)
        except OSError as exc:
            raise InvalidRequest("file not readable") from exc
        if len(data) > max_bytes:
            raise FileTooLarge(f"file is over the limit of {max_bytes} bytes")
        return data, real.name
