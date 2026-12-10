import math
import tomllib
from pathlib import Path

import pandas as pd
import pytest

from waveform2flatfile.config import parse_config
from waveform2flatfile.pipeline import flatfile_columns, process
from waveform2flatfile.sources.fdsn import Station, write_stations

from .s2s_db import build_db

VS30_CSV = """\
network,station,station_latitude,station_longitude,vs30,vs30_source,vs30_measured
FR,STR,48.58,7.76,620.0,Vs30 measured (MASW),True
RA,OGSM,48.0,7.0,450.0,Vs30 inferred from slope,False
"""


def _config(tmp_path: Path, example_config_text: str, sources=None):
    raw = tomllib.loads(example_config_text)
    (tmp_path / "vs30.csv").write_text(VS30_CSV)
    raw["flatfile"]["vs30_table"] = str(tmp_path / "vs30.csv")
    raw["run"] = {"workdir": str(tmp_path / "run"), "db": build_db(tmp_path / "t.sqlite")}
    raw["flatfile"]["path"] = str(tmp_path / "run" / "flatfile.csv")
    raw["intensity_measures"] = {"fas_frequencies": [0.1, 1.0], "sd_periods": [0.1, 1.0]}
    if sources is not None:
        raw["sources"] = sources
    return parse_config(raw, base_dir=tmp_path)


def test_process_writes_one_row_per_station_record(tmp_path, example_config_text):
    cfg = _config(tmp_path, example_config_text)
    summary = process(cfg, verbose=False)
    assert summary.rows_written == 3
    df = pd.read_csv(cfg.flatfile.path, dtype={"location": str})
    assert list(df.columns) == flatfile_columns(cfg)
    assert sorted(df["wfid"]) == [
        "evt20200101_FR.STR.00.HN",
        "evt20200101_RA.OGSM.00.HN",
        "evt20200101_XX.FAR.00.HH",
    ]
    row = df.set_index("station").loc["STR"]
    assert row["event_id"] == "evt20200101"
    assert row["channel"] == "HN"
    assert row["site_id"] == "FR.STR.00.HN"
    assert row["sensor_depth"] == 0.0
    assert row["n_components"] == 3
    assert row["repi"] == pytest.approx(10.27, abs=0.05)
    assert row["rhypo"] == pytest.approx((row["repi"] ** 2 + 25) ** 0.5)
    # intensity measures are computed for every record (synthetic noise, so
    # only check they are finite and positive)
    im_cols = [c for c in df.columns if c in ("PGA", "PGV") or c.startswith(("EAS(", "Sd("))]
    assert len(im_cols) == 2 + 2 + 2  # grids set in `_config`
    assert (df[im_cols] > 0).all().all()
    assert row["vs30"] == 620.0
    assert row["vs30_source"] == "Vs30 measured (MASW)"
    assert bool(row["vs30_measured"]) is True
    ogsm = df.set_index("station").loc["OGSM"]
    assert bool(ogsm["vs30_measured"]) is False
    far = df.set_index("station").loc["FAR"]  # not in the table
    assert math.isnan(far["vs30"])
    assert pd.isna(far["vs30_measured"])


def test_rerun_does_not_duplicate(tmp_path, example_config_text):
    cfg = _config(tmp_path, example_config_text)
    process(cfg, verbose=False)
    summary = process(cfg, verbose=False)
    assert summary.flatfile_rows == 3


def test_site_station_list_filters_records(tmp_path, example_config_text):
    sources = [
        {
            "type": "fdsn_site",
            "name": "vendenheim",
            "latitude": 48.669,
            "longitude": 7.797,
            "starttime": "2000-01-01",
            "endtime": "2026-01-01",
        }
    ]
    cfg = _config(tmp_path, example_config_text, sources)
    write_stations(
        [Station("FR", "STR", 48.58, 7.76, 140.0), Station("RA", "OGSM", 48.8, 7.9, 200.0)],
        cfg.run.workdir / "vendenheim.stations.csv",
    )
    summary = process(cfg, verbose=False)
    assert summary.rows_written == 2  # XX.FAR is outside the station radius


def test_instrument_selection(tmp_path, example_config_text):
    raw_text = example_config_text.replace(
        'instruments = ["HN", "HL", "HG", "HH", "BH", "EH"]', 'instruments = ["HH"]'
    )
    cfg = _config(tmp_path, raw_text)
    assert process(cfg, verbose=False).rows_written == 1


def test_site_and_record_ids():
    from waveform2flatfile.flatfile.row import make_site_id, make_wfid

    # co-located sensors at different depths or of different types are
    # separate observations
    assert make_site_id("FR", "STR", "00", "HH") != make_site_id("FR", "STR", "10", "HH")
    assert make_site_id("FR", "STR", "00", "HH") != make_site_id("FR", "STR", "00", "HN")
    assert make_site_id("CH", "BERGE", "", "HH") == "CH.BERGE..HH"
    assert make_wfid("20201204_0000059", "CH", "BERGE", "", "HH") == (
        "20201204_0000059_CH.BERGE..HH"
    )
