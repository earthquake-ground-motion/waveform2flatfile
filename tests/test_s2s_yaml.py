from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import yaml

from waveform2flatfile.config.s2s_yaml import build_download_config, merge, write_download_yaml

TEMPLATE = """
db: 'sqlite:///placeholder'
starttime: 2006-01-01T00:00:00
minmagnitude: 4.0
channel: ['HH?']
search_radius:
  minmag: 6
  maxmag: 7
  minmag_radius: 3
  maxmag_radius: 3
advanced_settings:
  max_concurrent_downloads: null
  traveltimes_model: 'ak135_ttp+'
"""


def test_merge_is_recursive_and_does_not_mutate():
    base = {"a": 1, "nested": {"x": 1, "y": 2}}
    out = merge(base, {"nested": {"y": 3, "z": 4}, "b": 2})
    assert out == {"a": 1, "b": 2, "nested": {"x": 1, "y": 3, "z": 4}}
    assert base == {"a": 1, "nested": {"x": 1, "y": 2}}


def test_build_download_config_overrides_template(tmp_path: Path):
    template = tmp_path / "download.yaml"
    template.write_text(TEMPLATE)
    cfg = build_download_config(
        overrides={
            "minmagnitude": 3.0,
            "channel": ["HN?", "HL?"],
            "starttime": datetime(2024, 1, 1, 1, 0, tzinfo=timezone(timedelta(hours=1))),
            "search_radius": {"minmag": 3},
            "advanced_settings": {"max_concurrent_downloads": 4},
        },
        db_url="sqlite:////abs/wv2ff.sqlite",
        template=template,
    )
    assert cfg["db"] == "sqlite:////abs/wv2ff.sqlite"
    assert cfg["minmagnitude"] == 3.0
    assert cfg["channel"] == ["HN?", "HL?"]
    assert cfg["starttime"] == "2024-01-01T00:00:00"  # converted to naive UTC
    assert cfg["search_radius"] == {
        "minmag": 3,
        "maxmag": 7,
        "minmag_radius": 3,
        "maxmag_radius": 3,
    }
    assert cfg["advanced_settings"]["traveltimes_model"] == "ak135_ttp+"
    assert cfg["advanced_settings"]["max_concurrent_downloads"] == 4

    out = write_download_yaml(cfg, tmp_path / "run" / "public.download.yaml")
    assert yaml.safe_load(out.read_text()) == cfg


def test_naive_datetime_kept():
    from waveform2flatfile.config.s2s_yaml import _yaml_safe

    assert _yaml_safe(datetime(2024, 5, 1, 12, 30)) == "2024-05-01T12:30:00"
    assert _yaml_safe(datetime(2024, 5, 1, 12, 30, tzinfo=UTC)) == "2024-05-01T12:30:00"
