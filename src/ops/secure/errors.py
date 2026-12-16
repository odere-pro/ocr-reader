from __future__ import annotations


class SecureError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
