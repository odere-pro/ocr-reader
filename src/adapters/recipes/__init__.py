"""``RecipeStore`` adapters: built-in recipes shipped with the package + learned recipes on disk / in memory.

Layout on disk (one folder per recipe):
    <root>/<recipe id>/recipe.toml
    <root>/<recipe id>/sample.json      regression sample: source rows + expected common-schema rows

Only a process that saves recipes needs ``tomli_w``. The most specific recipe comes first: recipes that
require phrases beat recipes that do not. A learned recipe wins over a built-in one.
"""

from __future__ import annotations

import os
import tomllib
from functools import cache
from importlib import resources
from pathlib import Path

from domain.recipe import Recipe, RecipeSample, matches


def dump_recipe(recipe: Recipe) -> str:
    import tomli_w

    return tomli_w.dumps(recipe.model_dump(exclude_none=True, exclude_defaults=False))


def load_recipe(text: str) -> Recipe:
    return Recipe.model_validate(tomllib.loads(text))


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)


def _load_sample(file) -> RecipeSample | None:  # type: ignore[no-untyped-def]
    """A corrupt sample counts as missing: ``recipes test`` fails that recipe, every other one still loads."""
    try:
        return RecipeSample.model_validate_json(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class _ReadOnlyFolder:
    """Recipes in a folder tree (package resources or a path)."""

    def __init__(self, root) -> None:  # type: ignore[no-untyped-def]
        self.root = root

    def items(self) -> list[tuple[Recipe, RecipeSample | None]]:
        out = []
        if not self.root.is_dir():
            return out
        for folder in sorted(self.root.iterdir(), key=lambda p: p.name):
            toml_file = folder.joinpath("recipe.toml")
            if not folder.is_dir() or not toml_file.is_file():
                continue
            try:
                recipe = load_recipe(toml_file.read_text(encoding="utf-8"))
            except Exception:  # noqa: S112  # a broken recipe file is skipped, never half-applied
                continue
            sample_file = folder.joinpath("sample.json")
            out.append((recipe, _load_sample(sample_file) if sample_file.is_file() else None))
        return out


def builtin_folder() -> _ReadOnlyFolder:
    return _ReadOnlyFolder(resources.files("adapters.recipes").joinpath("builtin"))


@cache
def _builtin_items() -> tuple[tuple[Recipe, RecipeSample | None], ...]:
    """The shipped recipes, read once: package files do not change while a process runs."""
    return tuple(builtin_folder().items())


class FsRecipeStore:
    """Learned recipes in ``root`` (owner-only files), plus the built-ins. A learned recipe with the same id wins."""

    def __init__(self, root: Path | str, *, include_builtin: bool = True) -> None:
        self.root = Path(root).expanduser()
        self.include_builtin = include_builtin

    def _all(self) -> list[tuple[Recipe, RecipeSample | None, str]]:
        found: dict[str, tuple[Recipe, RecipeSample | None, str]] = {}
        if self.include_builtin:
            for r, s in _builtin_items():
                found[r.id] = (r, s, "builtin")
        for r, s in _ReadOnlyFolder(self.root).items():
            found[r.id] = (r, s, str(self.root / r.id))
        return list(found.values())

    def find(self, kind: str, header: list[str], text: str) -> Recipe | None:
        hits = [r for r, _, _ in self._all() if matches(r, kind, header, text)]
        hits.sort(key=lambda r: len(r.fingerprint.required_phrases), reverse=True)
        return hits[0] if hits else None

    def get(self, recipe_id: str) -> tuple[Recipe, RecipeSample | None, str] | None:
        return next((x for x in self._all() if x[0].id == recipe_id), None)

    def list(self) -> list[tuple[Recipe, RecipeSample | None, str]]:
        return sorted(self._all(), key=lambda x: x[0].id)

    def save(self, recipe: Recipe, sample: RecipeSample | None) -> str:
        folder = self.root / recipe.id
        _write_private(folder / "recipe.toml", dump_recipe(recipe))
        if sample is not None:
            _write_private(folder / "sample.json", sample.model_dump_json(indent=1))
        return str(folder)


class MemoryRecipeStore:
    def __init__(self, *, include_builtin: bool = False) -> None:
        self.saved: dict[str, tuple[Recipe, RecipeSample | None]] = {}
        self.include_builtin = include_builtin

    def _all(self) -> list[tuple[Recipe, RecipeSample | None, str]]:
        learned = [(r, s, f"memory://{r.id}") for r, s in self.saved.values()]
        builtin = [(r, s, "builtin") for r, s in _builtin_items()] if self.include_builtin else []
        return learned + [x for x in builtin if x[0].id not in self.saved]

    def find(self, kind: str, header: list[str], text: str) -> Recipe | None:
        hits = [r for r, _, _ in self._all() if matches(r, kind, header, text)]
        hits.sort(key=lambda r: len(r.fingerprint.required_phrases), reverse=True)
        return hits[0] if hits else None

    def get(self, recipe_id: str) -> tuple[Recipe, RecipeSample | None, str] | None:
        return next((x for x in self._all() if x[0].id == recipe_id), None)

    def list(self) -> list[tuple[Recipe, RecipeSample | None, str]]:
        return sorted(self._all(), key=lambda x: x[0].id)

    def save(self, recipe: Recipe, sample: RecipeSample | None) -> str:
        self.saved[recipe.id] = (recipe, sample)
        return f"memory://{recipe.id}"
