"""Build step: make the Python runtime and the package folders small and quick to import.

prune.py python HOME                                drop what never runs from a standalone CPython
prune.py site FOLDER PYPROJECT [PACKAGE_DIR ...]    drop the named package folders, write the version, compile
"""

from __future__ import annotations

import compileall
import py_compile
import shutil
import sys
import tomllib
from pathlib import Path

STDLIB_UNUSED = (
    *("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data", "site-packages"),
    *("turtle.py", "venv"),
)
"""Only what no library imports. The `pydoc` and `xmlrpc` modules stay, because defusedxml loads both."""
PILLOW_UNUSED = ("PIL/_avif*.so", "PIL/_imagingft*.so", "pillow.libs/libavif*", "pillow.libs/libharfbuzz*",
                 "pillow.libs/libfreetype*")  # fmt: skip
"""
Codecs and text drawing of Pillow that no reader uses: AVIF, and fonts with the libraries only they
link.
"""
DROP_DIRS = frozenset({"tests", "test", "__pycache__"})
DROP_SUFFIXES = frozenset({".pyi", ".c", ".h", ".pxd", ".pyx", ".a"})
DROP_NAMES = frozenset({"RECORD", "INSTALLER", "REQUESTED", "direct_url.json"})


def remove(path: Path) -> None:
    shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink(missing_ok=True)


def compile_only(folder: Path) -> None:
    """Every module as a ``.pyc`` beside where its source was: smaller, and one stat per import instead of three."""
    mode = py_compile.PycInvalidationMode.UNCHECKED_HASH
    if not compileall.compile_dir(
        folder, quiet=1, workers=0, legacy=True, stripdir=str(folder), invalidation_mode=mode
    ):
        raise SystemExit(f"a file in {folder} does not compile")
    for source in folder.rglob("*.py"):
        source.unlink()


def prune_python(home: Path) -> None:
    """It removes Tcl, Tk and a shared libpython, which the static binary does not load."""
    for path in home.iterdir():
        if path.name not in ("bin", "lib"):
            remove(path)
    for path in (home / "bin").iterdir():
        if path.name != "python3.12":
            remove(path)
    for path in (home / "lib").iterdir():
        if path.name != "python3.12":
            remove(path)
    lib = home / "lib" / "python3.12"
    for path in [
        *(lib / name for name in STDLIB_UNUSED),
        *lib.glob("config-*"),
        *lib.glob("lib-dynload/_t[ek]*.so"),
        *lib.glob("lib-dynload/_dbm*.so"),
    ]:
        remove(path)
    for path in sorted(lib.rglob("__pycache__"), reverse=True):
        remove(path)
    (lib / "site-packages").mkdir()
    compile_only(lib)


def prune_site(site: Path, project: Path, unused: list[str]) -> None:
    """A wrong name fails the build, and so does a pattern that matches nothing. The version comes from
    the dist-info folder, which importlib.metadata reads.
    """
    for name in unused:
        shutil.rmtree(site / name)
    for pattern in PILLOW_UNUSED:
        for path in [*site.glob(pattern)] or [site / pattern]:
            path.unlink()
    for path in sorted(site.rglob("*"), reverse=True):
        if (path.is_dir() and path.name in DROP_DIRS) or (
            path.is_file() and (path.suffix in DROP_SUFFIXES or path.name in DROP_NAMES)
        ):
            remove(path)
    remove(site / "bin")
    version = tomllib.loads(project.read_text())["project"]["version"]
    info = site / f"ocr_reader-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: ocr-reader\nVersion: {version}\n")
    compile_only(site)


if __name__ == "__main__":
    if sys.argv[1] == "python":
        prune_python(Path(sys.argv[2]))
    else:
        prune_site(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:])
