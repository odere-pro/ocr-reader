"""``ReaderConfig`` paths: ``~`` expands everywhere; only the cached default service makes them absolute."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import ocr_reader
from ocr_reader import ReaderConfig

from .test_use_case import hb_csv

PATH_FIELDS = ("out_dir", "recipes_dir", "events_file", "run_db")


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.mark.req("REQ-32")
@pytest.mark.parametrize("field", PATH_FIELDS)
def test_every_path_field_expands_the_home_folder(home, field):
    assert getattr(ReaderConfig.model_validate({field: "~/x"}), field) == home / "x"


@pytest.mark.req("REQ-32")
def test_bank_registry_paths_expand_the_home_folder(home):
    cfg = ReaderConfig.model_validate({"extra_bank_registries": ["~/a.toml", "b.toml"]})
    assert cfg.extra_bank_registries == [home / "a.toml", Path("b.toml")]


@pytest.mark.req("REQ-32")
def test_every_path_in_the_config_is_covered():
    paths = {n for n, f in ReaderConfig.model_fields.items() if "Path" in str(f.annotation)}
    assert paths == {*PATH_FIELDS, "extra_bank_registries"}


@pytest.mark.req("REQ-32")
def test_defaults_expand_but_stay_relative(home):
    cfg = ReaderConfig()
    assert cfg.recipes_dir == home / ".ocr-reader" / "recipes"
    assert cfg.out_dir == Path("out")
    assert cfg.run_db is None


@pytest.mark.req("REQ-32")
def test_an_unknown_user_is_a_config_error():
    with pytest.raises(ValidationError, match="home directory"):
        ReaderConfig.model_validate({"out_dir": "~no-such-user-here/x"})


@pytest.mark.req("REQ-32")
def test_default_service_pins_relative_paths_to_the_folder_of_the_call(tmp_path, monkeypatch):
    """The same folder spelled differently is the same service."""
    built: list[Any] = []
    real_build = ocr_reader.build_service

    def spy(config=None, **kw):
        built.append(config)
        return real_build(config, **kw)

    monkeypatch.setattr(ocr_reader, "build_service", spy)
    monkeypatch.setattr(ocr_reader, "_default_services", {})
    monkeypatch.setattr(ocr_reader, "_atexit_registered", True)
    cfg = ReaderConfig.model_validate(
        {"provider": "openai", "recipes_dir": "recipes", "verify_model_server": False, "run_db": "runs.db"}
    )
    name, data = hb_csv()
    folders = [tmp_path / "a", tmp_path / "b"]
    try:
        for folder in folders:
            folder.mkdir()
            monkeypatch.chdir(folder)
            result = ocr_reader.parse_statement(data, filename=name, config=cfg)
            assert Path(result.artifacts["report"]).is_relative_to((folder / "out").resolve())
        assert [c.out_dir for c in built] == [(f / "out").resolve() for f in folders]
        assert [c.run_db for c in built] == [(f / "runs.db").resolve() for f in folders]
        ocr_reader.parse_statement(
            data, filename=name, config=cfg.model_copy(update={"out_dir": folders[1] / "x" / ".." / "out"})
        )
        assert len(built) == 2
        assert cfg.out_dir == Path("out")
    finally:
        ocr_reader._close_default_services()
