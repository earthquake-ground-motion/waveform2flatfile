import pytest

from waveform2flatfile.config import load_config
from waveform2flatfile.flatfile.columns import (
    METADATA_COLUMNS,
    QUALITY_COLUMNS,
    build_columns,
    format_value,
    spectral_columns,
)
from waveform2flatfile.pipeline import flatfile_columns


@pytest.mark.parametrize(
    "value, expected",
    [(0.01, "0.01"), (0.02, "0.02"), (1, "1.0"), (100.0, "100.0"), (0.0123456, "0.01235")],
)
def test_format_value(value, expected):
    assert format_value(value) == expected


def test_spectral_columns_match_spec_style():
    assert spectral_columns("FAS_EW", [0.01, 0.02, 100.0]) == [
        "FAS_EW(0.01)",
        "FAS_EW(0.02)",
        "FAS_EW(100.0)",
    ]


def test_spectral_columns_reject_collisions():
    with pytest.raises(ValueError):
        spectral_columns("Sd", [1.00001, 1.00002])


def test_column_order(example_config_path):
    cfg = load_config(example_config_path)
    cols = flatfile_columns(cfg)
    n_f = len(cfg.intensity_measures.fas_frequencies)
    n_t = len(cfg.intensity_measures.sd_periods)
    assert cols[: len(METADATA_COLUMNS)] == list(METADATA_COLUMNS)
    i = len(METADATA_COLUMNS)
    assert cols[i : i + 2] == ["PGA", "PGV"]
    assert cols[i + 2].startswith("EAS(")
    assert cols[i + 2 + n_f].startswith("Sd(")
    assert cols[-len(QUALITY_COLUMNS) :] == list(QUALITY_COLUMNS)
    assert len(cols) == len(METADATA_COLUMNS) + 2 + n_f + n_t + len(QUALITY_COLUMNS)


def test_build_columns_rejects_duplicates():
    with pytest.raises(ValueError):
        build_columns(["PGA", "PGA"])
