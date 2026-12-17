"""Local miniSEED source: processed records listed in a flatfile-style CSV.

The records are already processed (filtered acceleration), so they skip the
stream2segment database and the processing chain: each one is read, checked
and passed straight to the intensity measures.

The CSV (`records` option) has the flatfile metadata columns, one row per
record, plus `processed_waveform`: the path of the record's miniSEED file,
relative to the CSV's folder. A flatfile written by `wv2ff run` with
`[flatfile] processed_waveforms_dir` set is such a CSV, so records can be
exported and ingested again ("roundtrip").

Columns:

* required: `event_id`, `event_time`, `event_longitude`, `event_latitude`,
  `hypocentral_depth`, `preferred_magnitude`, `network`, `station`,
  `location`, `channel` (band + instrument code, e.g. "HN"),
  `station_longitude`, `station_latitude`, `processed_waveform`;
* optional: every other flatfile metadata column. `wfid` and `site_id` are
  built from the identifiers when missing, `repi` and `rhypo` computed from
  the coordinates when blank, and `vs30`, `vs30_source`, `vs30_measured`
  taken from the Vs30 table (`[flatfile] vs30_table` or the ESM list) when
  blank. The quality columns (corner frequencies, usable band) are copied
  when present; a blank `usable_fmin` / `usable_fmax` is filled from the
  horizontal corners (`lowcut_EW`, `lowcut_NS`, `highcut_EW`, `highcut_NS`)
  when those are given.

Each miniSEED file must hold the N and E components (Z optional) of one
record, as acceleration in `units` (default cm/s^2, as exported), with
equal sampling rate, start time and length. Records that are not are
skipped and logged.

TOML:

```toml
[[sources]]
type = "local_mseed"
name = "private_network"
records = "./private_records/records.csv"
# units = "cm/s^2"   # or "m/s^2"
```
"""

from __future__ import annotations

import logging
import math
import os
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import pandas as pd
from obspy import read

from waveform2flatfile.config.schema import Config, ConfigError, SourceConfig
from waveform2flatfile.flatfile.columns import (
    METADATA_COLUMNS,
    QUALITY_COLUMNS,
    WAVEFORM_PATH_COLUMN,
)
from waveform2flatfile.metadata.distances import (
    epicentral_distance_km,
    hypocentral_distance_km,
)
from waveform2flatfile.processing.prepare import ACCELERATION_UNITS, finalise_im_stream
from waveform2flatfile.processing.quality import RecordRejected, check_components
from waveform2flatfile.sources.base import SOURCES

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS: tuple[str, ...] = (
    "event_id",
    "event_time",
    "event_longitude",
    "event_latitude",
    "hypocentral_depth",
    "preferred_magnitude",
    "network",
    "station",
    "location",
    "channel",
    "station_longitude",
    "station_latitude",
    WAVEFORM_PATH_COLUMN,
)

_TEXT_COLUMNS = (
    "wfid",
    "event_id",
    "event_time",
    "magnitude_type",
    "magnitude_agency",
    "site_id",
    "network",
    "station",
    "location",
    "channel",
    "vs30_source",
    "snr_window",
    WAVEFORM_PATH_COLUMN,
)
_UNITS = ("cm/s^2", "m/s^2")


def read_records_table(path: str | Path) -> pd.DataFrame:
    """Read the records CSV; identifiers stay text ("00" stays "00")."""
    path = Path(path)
    table = pd.read_csv(
        path, dtype={c: str for c in _TEXT_COLUMNS}, keep_default_na=False, na_values={}
    )
    missing = [c for c in REQUIRED_COLUMNS if c not in table.columns]
    if missing:
        raise ConfigError(f"{path}: missing column(s) {', '.join(missing)}")
    for col in table.columns:
        if col not in _TEXT_COLUMNS and col != "vs30_measured":
            table[col] = pd.to_numeric(table[col].replace("", math.nan), errors="coerce")
    return table


def read_record(path: str | Path, units: str = ACCELERATION_UNITS):
    """The N, E (and Z) acceleration of one record, in cm/s^2, ready for the IMs.

    Raises `RecordRejected` if the file lacks a horizontal component, has
    gaps or mixed sampling rates, or its components do not overlap.
    """
    st = check_components(read(str(path)), inventory=None)
    return finalise_im_stream(st, units)


def _blank(value: Any) -> bool:
    return value is None or value == "" or (isinstance(value, float) and math.isnan(value))


def _bool_or_none(value: Any) -> bool | None:
    if _blank(value):
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "t", "yes", "y", "1"}


def fill_usable_band(row: dict[str, Any]) -> None:
    """Fill a blank `usable_fmin` / `usable_fmax` from the horizontal corners.

    As in the processing chain: the higher of the two lowcuts and the lower of
    the two highcuts. Left blank when either corner of the pair is missing.
    """
    for col, corners, pick in (
        ("usable_fmin", ("lowcut_EW", "lowcut_NS"), max),
        ("usable_fmax", ("highcut_EW", "highcut_NS"), min),
    ):
        values = [row.get(c) for c in corners]
        if _blank(row.get(col)) and not any(_blank(v) for v in values):
            row[col] = float(pick(values))


def metadata_row(
    rec: dict[str, Any], vs30: dict[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Flatfile metadata of one CSV row, with the derivable blanks filled in."""
    from waveform2flatfile.flatfile.row import make_site_id, make_wfid

    row = {c: rec.get(c, math.nan) for c in METADATA_COLUMNS}
    net, sta, loc, inst = (str(rec[c]) for c in ("network", "station", "location", "channel"))
    inst = inst[:2]
    row["channel"] = inst
    if _blank(row["site_id"]):
        row["site_id"] = make_site_id(net, sta, loc, inst)
    if _blank(row["wfid"]):
        row["wfid"] = make_wfid(str(rec["event_id"]), net, sta, loc, inst)
    if _blank(row["repi"]):
        row["repi"] = epicentral_distance_km(
            rec["event_latitude"],
            rec["event_longitude"],
            rec["station_latitude"],
            rec["station_longitude"],
        )
    if _blank(row["rhypo"]):
        row["rhypo"] = hypocentral_distance_km(row["repi"], rec["hypocentral_depth"])
    site = (vs30 or {}).get(f"{net}.{sta}")
    if _blank(row["vs30"]) and site:
        row["vs30"] = site["vs30"]
        row["vs30_source"] = site["vs30_source"]
        row["vs30_measured"] = site["vs30_measured"]
    for col in ("magnitude_type", "magnitude_agency", "vs30_source"):
        if _blank(row[col]):
            row[col] = ""
    row["vs30_measured"] = _bool_or_none(row["vs30_measured"])
    return row


@SOURCES.register("local_mseed")
class LocalMseedSource:
    uses_database = False
    """Records go straight to the flatfile, not through stream2segment."""

    def __init__(self, source: SourceConfig, config: Config) -> None:
        self.source = source
        self.config = config
        if "records" not in source.options:
            raise ConfigError(f"source '{source.name}': missing 'records' (the records CSV)")
        # relative paths are resolved against the config file's folder when loading
        self.records_path = Path(source.options["records"])
        self.units = source.options.get("units", ACCELERATION_UNITS)
        if self.units not in _UNITS:
            raise ConfigError(f"source '{source.name}': units must be one of {_UNITS}")
        unknown = set(source.options) - {"records", "units"}
        if unknown:
            raise ConfigError(f"source '{source.name}': unknown option(s) {sorted(unknown)}")

    def populate(self) -> int:
        """Nothing to download or ingest: the records are read when processing."""
        if not self.records_path.is_file():
            raise FileNotFoundError(f"{self.records_path} not found")
        return 0

    def rows(self, row_cfg: dict[str, Any]) -> list[dict[str, Any]]:
        """One flatfile row per readable record of the CSV; others are logged and skipped.

        Records are read in parallel when `[processing] multi_process` is set.
        """
        table = read_records_table(self.records_path)
        folder = self.records_path.parent
        jobs = []
        for rec in table.to_dict("records"):
            row = metadata_row(rec, row_cfg.get("vs30"))
            if row["channel"] in row_cfg["instruments"]:
                jobs.append((rec, row, str(folder / str(rec[WAVEFORM_PATH_COLUMN]))))
        settings = (
            self.units,
            self.config.intensity_measures,
            bool(row_cfg.get("include_quality_columns", True)),
            row_cfg.get("flatfile_dir") if row_cfg.get("processed_waveforms_dir") else None,
        )
        workers = _n_workers(self.config.processing.multi_process)
        if workers > 1 and len(jobs) > 1:
            # spawn: the same on every platform and safe in a threaded parent
            with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
                results = list(pool.map(_record_row, jobs, repeat(settings), chunksize=8))
        else:
            results = [_record_row(job, settings) for job in jobs]
        rows = []
        for (_, row, _), (out, error) in zip(jobs, results, strict=True):
            if error:
                logger.warning("%s: %s skipped: %s", self.source.name, row["wfid"], error)
            else:
                rows.append(out)
        if len(rows) < len(jobs):
            logger.warning("%s: %d record(s) skipped", self.source.name, len(jobs) - len(rows))
        return rows


def _n_workers(multi_process: bool | int) -> int:
    if multi_process is True:
        return os.cpu_count() or 1
    return max(1, int(multi_process or 1))


def _record_row(
    job: tuple[dict[str, Any], dict[str, Any], str], settings: tuple
) -> tuple[dict[str, Any] | None, str | None]:
    """The flatfile row of one record, or the reason it was skipped."""
    from waveform2flatfile.flatfile.row import IM_NAMES
    from waveform2flatfile.ims import INTENSITY_MEASURES

    rec, row, path = job
    units, ims_cfg, quality, flatfile_dir = settings
    try:
        stream = read_record(path, units)
    except (RecordRejected, FileNotFoundError, TypeError, ValueError) as exc:
        return None, str(exc) or type(exc).__name__
    row = dict(row)
    for name in IM_NAMES:
        row.update(INTENSITY_MEASURES.get(name).compute(stream, ims_cfg))
    if quality:
        row.update({c: rec.get(c, math.nan) for c in QUALITY_COLUMNS})
        row["n_components"] = len(stream)
        row["vertical_snr_ok"] = _bool_or_none(row["vertical_snr_ok"])
        if _blank(row["snr_window"]):
            row["snr_window"] = ""
        fill_usable_band(row)
    if flatfile_dir:
        row[WAVEFORM_PATH_COLUMN] = os.path.relpath(path, flatfile_dir)
    return row, None
