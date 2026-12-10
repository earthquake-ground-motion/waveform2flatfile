import tomllib
from pathlib import Path

import pytest

from waveform2flatfile.config import ConfigError, load_config, parse_config
from waveform2flatfile.config.schema import Grid


def test_example_config_loads(example_config_path: Path):
    cfg = load_config(example_config_path)
    base = example_config_path.parent
    assert cfg.run.workdir == (base / "wv2ff_run").resolve()
    assert cfg.run.db == f"sqlite:///{(base / 'wv2ff_run' / 'wv2ff.sqlite').resolve()}"
    assert [s.type for s in cfg.sources] == ["fdsn"]
    assert cfg.sources[0].name == "public"
    assert "download" in cfg.sources[0].options
    assert len(cfg.intensity_measures.fas_frequencies) == 301
    assert len(cfg.intensity_measures.sd_periods) == 105
    assert cfg.flatfile.format == "csv"


def test_postgres_url_unchanged(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["run"]["db"] = "postgresql://user@host/db"
    assert parse_config(raw).run.db == "postgresql://user@host/db"


def test_missing_sources_rejected(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    del raw["sources"]
    with pytest.raises(ConfigError, match="sources"):
        parse_config(raw)


def test_duplicate_source_names_rejected(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["sources"].append(dict(raw["sources"][0]))
    with pytest.raises(ConfigError, match="unique"):
        parse_config(raw)


def test_unknown_processing_key_rejected(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["processing"]["not_a_key"] = 1
    with pytest.raises(ConfigError, match="processing"):
        parse_config(raw)


@pytest.mark.parametrize(
    "value",
    [
        [1.0, 0.5],
        [0.0, 1.0],
        {"min": 0, "max": 1, "num": 3, "spacing": "log"},
        {"min": 0.1, "max": 1, "num": 3, "spacing": "cubic"},
        {"min": 0.1, "max": 1},
        "0.1",
    ],
)
def test_bad_grids_rejected(value):
    with pytest.raises(ConfigError):
        Grid.from_toml(value, "grid")


def test_explicit_and_generated_grids():
    assert Grid.from_toml([0.1, 1, 10], "g").values == (0.1, 1.0, 10.0)
    g = Grid.from_toml({"min": 0.1, "max": 10, "num": 3}, "g")
    assert g.values == pytest.approx((0.1, 1.0, 10.0))


def test_only_csv_format_accepted(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["flatfile"]["format"] = "parquet"
    with pytest.raises(ConfigError, match="csv"):
        parse_config(raw)


def test_intensity_measure_defaults(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    from_template = parse_config(raw).intensity_measures
    del raw["intensity_measures"]
    defaults = parse_config(raw).intensity_measures
    assert defaults == from_template  # template documents the defaults
    assert defaults.fas_frequencies.values[0] == pytest.approx(0.1)
    assert defaults.fas_frequencies.values[-1] == pytest.approx(100.0)
    assert defaults.sd_periods.values[0] == pytest.approx(0.01)
    assert defaults.sd_periods.values[-1] == pytest.approx(10.0)
    assert defaults.damping == 0.05
    assert defaults.bandwidth is None
    assert defaults.normalize is True
    assert defaults.simplified is False
    assert defaults.sdrot_percentile == 50.0


def test_partial_intensity_measures_override(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["intensity_measures"] = {"sd_periods": [0.1, 1.0]}
    ims = parse_config(raw).intensity_measures
    assert ims.sd_periods.values == (0.1, 1.0)
    assert len(ims.fas_frequencies) == 301


def test_unknown_intensity_measure_key_rejected(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["intensity_measures"]["periods"] = [1.0]
    with pytest.raises(ConfigError, match="unknown"):
        parse_config(raw)


def test_smoothing_and_rotation_settings_read(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["intensity_measures"] = {
        "bandwidth": 40,
        "normalize": False,
        "simplified": True,
        "sdrot_percentile": 100,
    }
    ims = parse_config(raw).intensity_measures
    assert ims.bandwidth == 40.0
    assert ims.normalize is False
    assert ims.simplified is True
    assert ims.sdrot_percentile == 100.0


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("bandwidth", 0, "bandwidth"),
        ("bandwidth", "40", "number"),
        ("normalize", 1, "true or false"),
        ("sdrot_percentile", 101, "sdrot_percentile"),
        ("num_proc", 2, "unknown"),
    ],
)
def test_bad_im_settings_rejected(example_config_text: str, key, value, message):
    raw = tomllib.loads(example_config_text)
    raw["intensity_measures"] = {key: value}
    with pytest.raises(ConfigError, match=message):
        parse_config(raw)


def test_konno_ohmachi_not_a_processing_setting(example_config_text: str):
    raw = tomllib.loads(example_config_text)
    raw["processing"]["konno_ohmachi_bandwidth"] = 40
    with pytest.raises(ConfigError, match="processing"):
        parse_config(raw)
