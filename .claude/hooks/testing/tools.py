"""Where the tests find the tools the hooks look for: the venv's ruff and the machine's PATH.

Spec: hook_cases_test.py.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

RUFF = Path(sys.prefix) / "bin" / "ruff"
if not RUFF.is_file():
    RUFF = Path(shutil.which("ruff") or RUFF)

RUFF_LINKS = {".venv/bin/ruff": str(RUFF)}
REAL_PATH = {"PATH": os.environ.get("PATH", "")}
GIT_ONLY_PATH = {"PATH": str(Path(shutil.which("git") or "/usr/bin/git").parent)}
GIT_INIT = (("git", "init", "-q"),)
GIT_COMMIT = (
    ("git", "add", "-A"),
    ("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"),
)
