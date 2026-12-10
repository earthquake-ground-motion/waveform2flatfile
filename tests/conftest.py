from importlib.resources import files
from pathlib import Path

import pytest


@pytest.fixture
def example_config_text() -> str:
    return files("waveform2flatfile").joinpath("templates", "config.toml").read_text()


@pytest.fixture
def example_config_path(tmp_path: Path, example_config_text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(example_config_text)
    return path
