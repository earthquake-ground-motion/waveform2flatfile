"""Ingestion of processed records from miniSEED files listed in a CSV."""

import math
import tomllib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from obspy import Stream, Trace, UTCDateTime

from waveform2flatfile.config import parse_config
from waveform2flatfile.config.schema import ConfigError
from waveform2flatfile.flatfile.columns import (
    METADATA_COLUMNS,
    QUALITY_COLUMNS,
    WAVEFORM_PATH_COLUMN,
    build_columns,
)
from waveform2flatfile.pipeline import flatfile_columns, process
from waveform2flatfile.processing.quality import RecordRejected
from waveform2flatfile.sources.local_mseed import (
    fill_usable_band,
    metadata_row,
    read_record,
    read_records_table,
)

from .s2s_db import SAMPLING_RATE, synthetic_record
from .test_pipeline import VS30_CSV, _config

START = UTCDateTime(2020, 1, 1, 12, 0, 0)

CSV_HEADER = (
    "event_id,event_time,event_longitude,event_latitude,hypocentral_depth,"
    "preferred_magnitude,network,station,location,channel,station_longitude,"
    "station_latitude,processed_waveform"
)
CSV_ROW = "ev1,2020-01-01T12:00:00,7.7,48.5,5.0,3.1,FR,STR,00,HN,7.76,48.58,wf/ev1.mseed"


def _write_record(path: Path, components: str = "NEZ", scale: float = 1.0, **header) -> None:
    traces = []
    for i, comp in enumerate(components):
        stats = dict(
            network="FR",
            station="STR",
            location="00",
            channel=f"HN{comp}",
            sampling_rate=SAMPLING_RATE,
            starttime=START,
        )
        stats.update(header)
        traces.append(Trace(data=scale * synthetic_record(i) / 1e3, header=stats))
    path.parent.mkdir(parents=True, exist_ok=True)
    Stream(traces).write(str(path), format="MSEED", encoding="FLOAT64")


def _file_config(tmp_path: Path, example_config_text: str, records, multi_process=False, **source):
    """A config whose only source is `local_mseed` (no database)."""
    raw = tomllib.loads(example_config_text)
    raw["processing"]["multi_process"] = multi_process
    (tmp_path / "vs30.csv").write_text(VS30_CSV)
    raw["run"] = {"workdir": str(tmp_path / "run_b")}
    raw["sources"] = [{"type": "local_mseed", "name": "local", "records": str(records), **source}]
    raw["flatfile"]["path"] = str(tmp_path / "out_b" / "flatfile.csv")
    raw["flatfile"]["vs30_table"] = str(tmp_path / "vs30.csv")
    raw["intensity_measures"] = {"fas_frequencies": [0.1, 1.0], "sd_periods": [0.1, 1.0]}
    return parse_config(raw, base_dir=tmp_path)


# --- records table -----------------------------------------------------------


def test_records_table_keeps_identifiers_as_text(tmp_path):
    path = tmp_path / "r.csv"
    path.write_text(f"{CSV_HEADER},vs30\n{CSV_ROW},\n")
    table = read_records_table(path)
    rec = table.iloc[0]
    assert rec["location"] == "00"
    assert rec["event_id"] == "ev1"
    assert rec["preferred_magnitude"] == 3.1
    assert math.isnan(rec["vs30"])


def test_records_table_requires_columns(tmp_path):
    path = tmp_path / "r.csv"
    header = CSV_HEADER.replace(",processed_waveform", "")
    path.write_text(f"{header}\n{CSV_ROW.rsplit(',', 1)[0]}\n")
    with pytest.raises(ConfigError, match="processed_waveform"):
        read_records_table(path)


def test_metadata_row_fills_derivable_blanks(tmp_path):
    path = tmp_path / "r.csv"
    path.write_text(f"{CSV_HEADER},repi,rhypo,vs30\n{CSV_ROW},,,\n")
    rec = read_records_table(path).iloc[0].to_dict()
    vs30 = {"FR.STR": {"vs30": 620.0, "vs30_source": "MASW", "vs30_measured": True}}
    row = metadata_row(rec, vs30)
    assert list(row) == list(METADATA_COLUMNS)
    assert row["wfid"] == "ev1_FR.STR.00.HN"
    assert row["site_id"] == "FR.STR.00.HN"
    assert row["repi"] == pytest.approx(9.94, abs=0.05)
    assert row["rhypo"] == pytest.approx(math.hypot(row["repi"], 5.0))
    assert (row["vs30"], row["vs30_source"], row["vs30_measured"]) == (620.0, "MASW", True)


def test_metadata_row_keeps_given_values(tmp_path):
    path = tmp_path / "r.csv"
    path.write_text(
        f"{CSV_HEADER},wfid,repi,rhypo,vs30,vs30_source,vs30_measured\n"
        f"{CSV_ROW},my_id,1.5,2.5,300,own,False\n"
    )
    rec = read_records_table(path).iloc[0].to_dict()
    vs30 = {"FR.STR": {"vs30": 620.0, "vs30_source": "MASW", "vs30_measured": True}}
    row = metadata_row(rec, vs30)
    assert (row["wfid"], row["repi"], row["rhypo"]) == ("my_id", 1.5, 2.5)
    assert (row["vs30"], row["vs30_source"], row["vs30_measured"]) == (300.0, "own", False)


def test_usable_band_from_horizontal_corners():
    corners = {"lowcut_EW": 0.2, "lowcut_NS": 0.3, "highcut_EW": 25.0, "highcut_NS": 20.0}
    row = {**corners, "usable_fmin": math.nan, "usable_fmax": ""}
    fill_usable_band(row)
    assert (row["usable_fmin"], row["usable_fmax"]) == (0.3, 20.0)
    # given values are kept
    row = {**corners, "usable_fmin": 0.5, "usable_fmax": 15.0}
    fill_usable_band(row)
    assert (row["usable_fmin"], row["usable_fmax"]) == (0.5, 15.0)
    # an incomplete pair leaves the band blank
    row = {**corners, "lowcut_NS": math.nan, "usable_fmin": math.nan, "usable_fmax": math.nan}
    fill_usable_band(row)
    assert math.isnan(row["usable_fmin"])
    assert row["usable_fmax"] == 20.0


# --- miniSEED records ----------------------------------------------------------


def test_read_record_units(tmp_path):
    _write_record(tmp_path / "a.mseed")
    _write_record(tmp_path / "b.mseed", scale=0.01)  # same record in m/s^2
    cm = read_record(tmp_path / "a.mseed")
    m = read_record(tmp_path / "b.mseed", units="m/s^2")
    assert sorted(tr.stats.channel[-1] for tr in cm) == ["E", "N", "Z"]
    for a, b in zip(cm, m, strict=True):
        np.testing.assert_allclose(a.data, b.data)


def test_read_record_without_vertical(tmp_path):
    _write_record(tmp_path / "a.mseed", components="NE")
    assert len(read_record(tmp_path / "a.mseed")) == 2


def test_read_record_rejects_missing_horizontal(tmp_path):
    _write_record(tmp_path / "a.mseed", components="NZ")
    with pytest.raises(RecordRejected):
        read_record(tmp_path / "a.mseed")


# --- configuration -------------------------------------------------------------


def test_local_only_config_needs_no_database(tmp_path, example_config_text):
    cfg = _file_config(tmp_path, example_config_text, "records/r.csv")
    assert cfg.run.db is None
    assert cfg.sources[0].options["records"] == tmp_path / "records" / "r.csv"


@pytest.mark.parametrize(
    "options, message",
    [({"units": "g"}, "units"), ({"foo": 1}, "unknown option")],
)
def test_local_source_option_errors(tmp_path, example_config_text, options, message):
    from waveform2flatfile.pipeline import build_sources

    cfg = _file_config(tmp_path, example_config_text, "r.csv", **options)
    with pytest.raises(ConfigError, match=message):
        build_sources(cfg)


def test_waveform_path_column_is_last():
    cols = build_columns(["PGA"], include_waveform_path=True)
    assert cols[-1] == WAVEFORM_PATH_COLUMN
    assert WAVEFORM_PATH_COLUMN not in build_columns(["PGA"])


@pytest.mark.parametrize("multi_process", [False, 2])
def test_bad_records_are_skipped(tmp_path, example_config_text, multi_process):
    records = tmp_path / "records" / "r.csv"
    records.parent.mkdir()
    _write_record(records.parent / "wf" / "ev1.mseed")
    _write_record(records.parent / "wf" / "ev2.mseed", components="NZ")
    records.write_text(
        f"{CSV_HEADER}\n{CSV_ROW}\n"
        + CSV_ROW.replace("ev1", "ev2")
        + "\n"
        + CSV_ROW.replace("ev1", "ev3")  # file missing
        + "\n"
    )
    cfg = _file_config(tmp_path, example_config_text, records, multi_process)
    summary = process(cfg, verbose=False)
    assert summary.rows_written == 1
    df = pd.read_csv(cfg.flatfile.path)
    assert list(df.columns) == flatfile_columns(cfg)
    assert df["wfid"].tolist() == ["ev1_FR.STR.00.HN"]
    assert df["n_components"].tolist() == [3]
    assert (df[["PGA", "PGV"]] > 0).all().all()


# --- roundtrip -----------------------------------------------------------------


def test_roundtrip_database_to_mseed_and_back(tmp_path, example_config_text):
    """Database -> processed flatfile + miniSEED -> the same flatfile from miniSEED."""
    cfg_a = _config(tmp_path, example_config_text, processed_waveforms_dir="processed")
    process(cfg_a, verbose=False)
    text = {"location": str, WAVEFORM_PATH_COLUMN: str}
    a = pd.read_csv(cfg_a.flatfile.path, dtype=text).set_index("wfid")
    assert a.columns[-1] == WAVEFORM_PATH_COLUMN
    # paths are relative to the flatfile's folder
    for wfid, rel in a[WAVEFORM_PATH_COLUMN].items():
        assert (cfg_a.flatfile.path.parent / rel).resolve() == tmp_path / "processed" / (
            f"{wfid}.mseed"
        )

    cfg_b = _file_config(tmp_path, example_config_text, cfg_a.flatfile.path)
    assert process(cfg_b, verbose=False).rows_written == len(a)
    b = pd.read_csv(cfg_b.flatfile.path, dtype=text).set_index("wfid")
    assert WAVEFORM_PATH_COLUMN not in b.columns  # export is off in run B
    assert sorted(b.index) == sorted(a.index)
    b = b.loc[a.index]
    for col in METADATA_COLUMNS[1:]:
        pd.testing.assert_series_equal(a[col], b[col], check_dtype=False, rtol=1e-9)
    for col in QUALITY_COLUMNS:
        pd.testing.assert_series_equal(a[col], b[col], check_dtype=False)
    ims = [c for c in a.columns if c in ("PGA", "PGV") or c.startswith(("EAS(", "Sd("))]
    np.testing.assert_allclose(b[ims].to_numpy(), a[ims].to_numpy(), rtol=1e-6)


def test_roundtrip_with_export_writes_paths_to_the_input_files(tmp_path, example_config_text):
    cfg_a = _config(tmp_path, example_config_text, processed_waveforms_dir="processed")
    process(cfg_a, verbose=False)
    cfg_b = _file_config(tmp_path, example_config_text, cfg_a.flatfile.path)
    # with the export on, the column points at the input files (not copied)
    cfg_b = replace(
        cfg_b, flatfile=replace(cfg_b.flatfile, processed_waveforms_dir=tmp_path / "unused")
    )
    process(cfg_b, verbose=False)
    b = pd.read_csv(cfg_b.flatfile.path).set_index("wfid")
    for wfid, rel in b[WAVEFORM_PATH_COLUMN].items():
        assert (cfg_b.flatfile.path.parent / rel).resolve() == tmp_path / "processed" / (
            f"{wfid}.mseed"
        )
    assert not list((tmp_path / "unused").glob("*"))
