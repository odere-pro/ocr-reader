from __future__ import annotations

from pathlib import Path

import pytest

from adapters.recipes import FsRecipeStore, MemoryRecipeStore
from adapters.recipes.tests.test_recipes import HEADER, recipe
from application.ports import RecipeStore
from application.ports.fakes import FakeRecipeStore

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("RecipeLookup", "RecipeSave", "RecipeCatalog", "RecipeStore")


@pytest.fixture(params=["fake", "memory", "fs"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> RecipeStore:
    made = {
        "fake": FakeRecipeStore,
        "memory": MemoryRecipeStore,
        "fs": lambda: FsRecipeStore(tmp_path / "recipes", include_builtin=False),
    }
    return made[request.param]()


def test_a_saved_recipe_is_found_listed_and_read_back(store: RecipeStore) -> None:
    assert store.get("test-csv-abc") is None
    assert store.find("csv", ["no", "such"], "") is None
    learned = recipe()
    assert isinstance(store.save(learned, None), str)
    assert store.find("csv", HEADER, "") == learned
    found = store.get(learned.id)
    assert found is not None
    assert found[0] == learned
    assert [r.id for r, _, _ in store.list()] == [learned.id]
