import tomllib
from datetime import datetime

import pytest
import yaml
from obspy.geodetics import kilometers2degrees

from waveform2flatfile.config import ConfigError, parse_config
from waveform2flatfile.sources import SOURCES, fdsn
from waveform2flatfile.sources.fdsn import Station

SITE = {
    "type": "fdsn_site",
    "name": "vendenheim",
    "latitude": 48.669,
    "longitude": 7.797,
    "starttime": datetime(2000, 1, 1),
    "endtime": datetime(2026, 1, 1),
    "minmagnitude": 1.5,
}


def _cfg(tmp_path, example_config_text, **overrides):
    raw = tomllib.loads(example_config_text)
    raw["run"]["workdir"] = str(tmp_path / "run")
    raw["sources"] = [{**SITE, **overrides}]
    return parse_config(raw, base_dir=tmp_path)


def _source(cfg):
    return SOURCES.get("fdsn_site")(cfg.sources[0], cfg)


def test_download_config_is_station_first(tmp_path, example_config_text):
    cfg = _cfg(tmp_path, example_config_text)
    stations = [Station("FR", "STR", 48.58, 7.76, 140.0), Station("RA", "OGSM", 48.8, 7.9, 0.0)]
    dl = _source(cfg).download_config(stations)
    assert dl["db"] == cfg.run.db
    assert dl["search_radius"] == {"min": 0, "max": pytest.approx(kilometers2degrees(150))}
    assert dl["events_extra_params"]["maxradius"] == pytest.approx(kilometers2degrees(250))
    assert dl["events_extra_params"]["latitude"] == 48.669
    for key in (
        "minlatitude",
        "maxlatitude",
        "minlongitude",
        "maxlongitude",
        "mindepth",
        "maxdepth",
        "maxmagnitude",
    ):
        assert dl[key] is None
    assert dl["minmagnitude"] == 1.5
    assert dl["network"] == ["FR", "RA"]
    assert dl["station"] == ["OGSM", "STR"]
    assert "EH?" in dl["channel"] and "HN?" in dl["channel"]
    assert dl["starttime"] == "2000-01-01T00:00:00"


def test_stream2segment_accepts_generated_yaml(tmp_path, example_config_text):
    from stream2segment.download.inputvalidation import load_input

    cfg = _cfg(tmp_path, example_config_text)
    src = _source(cfg)
    fdsn.ensure_db_dir(cfg.run.db)
    path = fdsn.write_download_yaml(
        src.download_config([Station("FR", "STR", 48.58, 7.76, 140.0)]), src.yaml_path
    )
    _, kwargs = load_input(str(path))  # raises BadParam if invalid
    assert kwargs["event_params"]["maxradius"] == pytest.approx(kilometers2degrees(250))
    assert kwargs["event_params"]["minmagnitude"] == 1.5
    kwargs["engine"].dispose()


def test_prepare_writes_station_list(tmp_path, example_config_text, monkeypatch):
    cfg = _cfg(tmp_path, example_config_text)
    found = [Station("FR", "STR", 48.58, 7.76, 140.0)]
    monkeypatch.setattr(fdsn, "discover_stations", lambda *a, **k: found)
    src = _source(cfg)
    yaml_path = src.prepare()
    assert fdsn.read_stations(src.stations_path) == {("FR", "STR")}
    assert yaml.safe_load(yaml_path.read_text())["station"] == ["STR"]


def test_no_stations_is_an_error(tmp_path, example_config_text, monkeypatch):
    cfg = _cfg(tmp_path, example_config_text)
    monkeypatch.setattr(fdsn, "discover_stations", lambda *a, **k: [])
    with pytest.raises(RuntimeError, match="no stations"):
        _source(cfg).prepare()


def test_missing_site_option(tmp_path, example_config_text):
    cfg = _cfg(tmp_path, example_config_text)
    opts = dict(cfg.sources[0].options)
    del opts["latitude"]
    bad = type(cfg.sources[0])(type="fdsn_site", name="x", options=opts)
    with pytest.raises(ConfigError, match="latitude"):
        SOURCES.get("fdsn_site")(bad, cfg)
