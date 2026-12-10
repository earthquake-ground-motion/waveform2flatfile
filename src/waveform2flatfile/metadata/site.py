"""Station Vs30.

By default every run downloads the ESM ShakeMap master station list
(`ESM_STATION_LIST_URL`); no Vs30 dataset ships with the package. The
converted list is saved in the run directory (`ESM_CACHE_NAME`) as a record
of what was used, and is reused if a later download fails. A user Vs30 file,
set with `[flatfile] vs30_table`, replaces the ESM list (see
`read_vs30_table`).

The ESM columns are renamed to flatfile names:

| ESM           | waveform2flatfile   |
|---------------|---------------------|
| `Lat`         | `station_latitude`  |
| `Lon`         | `station_longitude` |
| `Network`     | `network`           |
| `Code`        | `station`           |
| `Vel`         | `vs30` (m/s)        |
| `Description` | `vs30_source`       |

and `vs30_measured` is added: `True` when `vs30_source` begins with
"Vs30 measured", otherwise `False`.

Local pre-corrected data (no StationXML) comes with a station table that uses
the flatfile column names; see `read_station_table`.

Flatfile rows take `vs30`, `vs30_source` and `vs30_measured` from the table,
matched on (network, station). Station coordinates from the table are used
only when the record has none (e.g. data without StationXML). Stations not in
the table get NaN / empty values.
"""

from __future__ import annotations

import io
import logging
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

ESM_STATION_LIST_URL = "https://esm-db.eu/esmws/shakemap/1/masterstationlist.txt"

ESM_COLUMNS = {
    "Lat": "station_latitude",
    "Lon": "station_longitude",
    "Network": "network",
    "Code": "station",
    "Vel": "vs30",
    "Description": "vs30_source",
}

VS30_TABLE_COLUMNS: tuple[str, ...] = (
    "network",
    "station",
    "station_latitude",
    "station_longitude",
    "vs30",
    "vs30_source",
    "vs30_measured",
)

MEASURED_PREFIX = "Vs30 measured"

ESM_CACHE_NAME = "esm_station_vs30.csv"
"""File name of the converted ESM list saved in the run directory."""


def convert_esm_station_list(text: str) -> pd.DataFrame:
    """Turn the ESM master station list (CSV text) into the Vs30 table."""
    df = pd.read_csv(io.StringIO(text), dtype={"Network": str, "Code": str, "Description": str})
    missing = sorted(set(ESM_COLUMNS) - set(df.columns))
    if missing:
        raise ValueError(f"ESM station list is missing column(s): {', '.join(missing)}")
    df = df.rename(columns=ESM_COLUMNS)
    for col in ("network", "station"):
        df[col] = df[col].fillna("").str.strip()
    df["vs30_source"] = df["vs30_source"].fillna("").str.strip()
    df["vs30"] = pd.to_numeric(df["vs30"], errors="coerce")
    df["vs30_measured"] = df["vs30_source"].str.startswith(MEASURED_PREFIX)
    df = df[(df["network"] != "") & (df["station"] != "")]
    dupes = df.duplicated(["network", "station"], keep="first")
    if dupes.any():
        logger.warning(
            "ESM station list: %d duplicate network.station entries, keeping the first",
            int(dupes.sum()),
        )
        df = df[~dupes]
    return df[list(VS30_TABLE_COLUMNS)].sort_values(["network", "station"]).reset_index(drop=True)


def fetch_esm_station_list(url: str = ESM_STATION_LIST_URL, timeout: float = 60) -> pd.DataFrame:
    """Download the ESM station list and convert it to the Vs30 table."""
    import requests

    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    return convert_esm_station_list(response.text)


@dataclass(frozen=True, slots=True)
class SiteInfo:
    vs30: float
    vs30_source: str
    vs30_measured: bool
    latitude: float
    longitude: float
    elevation: float = math.nan


STATION_TABLE_REQUIRED: tuple[str, ...] = (
    "network",
    "station",
    "station_longitude",
    "station_latitude",
    "vs30",
    "vs30_measured",
)
STATION_TABLE_OPTIONAL: dict[str, object] = {"station_elevation": 0.0, "vs30_source": ""}

_TRUE = {"true", "t", "yes", "y", "1"}
_FALSE = {"false", "f", "no", "n", "0"}


def read_station_table(path: Path) -> pd.DataFrame:
    """Read the station table that accompanies local pre-corrected data.

    Columns use the flatfile names. Required: `network`, `station`,
    `station_longitude`, `station_latitude` (decimal degrees), `vs30` (m/s,
    may be empty for unknown) and `vs30_measured` (true/false). Optional:
    `station_elevation` (m, default 0) and `vs30_source` (default "").
    Other columns are ignored. Raises `ValueError` on missing columns, missing
    coordinates, unreadable values or duplicate network.station entries.
    """
    df = pd.read_csv(
        path, dtype={"network": str, "station": str, "vs30_source": str}, keep_default_na=False
    )
    missing = [c for c in STATION_TABLE_REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"station table {path} is missing column(s): {', '.join(missing)}")
    for col, default in STATION_TABLE_OPTIONAL.items():
        if col not in df.columns:
            df[col] = default
    df["vs30_source"] = df["vs30_source"].astype(str).str.strip()
    df["station_elevation"] = df["station_elevation"].replace("", 0.0)
    for col in ("network", "station"):
        df[col] = df[col].astype(str).str.strip()
        if (df[col] == "").any():
            raise ValueError(f"station table {path}: empty '{col}' value(s)")

    for col in ("station_longitude", "station_latitude", "station_elevation", "vs30"):
        values = pd.to_numeric(df[col].replace("", math.nan), errors="coerce")
        bad = values.isna() & (df[col].astype(str).str.strip() != "")
        if col != "vs30":
            bad |= values.isna()
        if bad.any():
            rows = ", ".join(_ids(df[bad]))
            raise ValueError(f"station table {path}: invalid '{col}' for {rows}")
        df[col] = values

    measured = df["vs30_measured"].map(_parse_bool)
    if measured.isna().any():
        rows = ", ".join(_ids(df[measured.isna()]))
        raise ValueError(f"station table {path}: 'vs30_measured' must be true/false for {rows}")
    df["vs30_measured"] = measured.astype(bool)

    dupes = df.duplicated(["network", "station"], keep=False)
    if dupes.any():
        rows = ", ".join(sorted(set(_ids(df[dupes]))))
        raise ValueError(f"station table {path}: duplicate entries for {rows}")
    columns = [*STATION_TABLE_REQUIRED, *STATION_TABLE_OPTIONAL]
    return df[columns].reset_index(drop=True)


def station_table_sites(table: pd.DataFrame) -> dict[tuple[str, str], SiteInfo]:
    """(network, station) -> `SiteInfo` for a table from `read_station_table`."""
    return {
        (r.network, r.station): SiteInfo(
            vs30=float(r.vs30),
            vs30_source=r.vs30_source,
            vs30_measured=bool(r.vs30_measured),
            latitude=float(r.station_latitude),
            longitude=float(r.station_longitude),
            elevation=float(r.station_elevation),
        )
        for r in table.itertuples(index=False)
    }


def _ids(df: pd.DataFrame) -> list[str]:
    return [f"{n}.{s}" for n, s in zip(df["network"], df["station"], strict=True)]


def _parse_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return None


def read_vs30_table(path: Path) -> pd.DataFrame:
    """Read a user Vs30 file.

    Two layouts are accepted:

    * the ESM station list itself (`Lat`, `Lon`, `Code`, `Vel`, `Network`,
      `Description`), converted as described in this module;
    * flatfile column names. Required: `network`, `station`, `vs30` (m/s,
      may be empty for unknown) and `vs30_measured` (true/false). Optional:
      `vs30_source` (default ""), `station_latitude` and `station_longitude`
      (default NaN). Other columns are ignored.

    Raises `ValueError` on missing columns, unreadable values or duplicate
    network.station entries.
    """
    path = Path(path)
    header = pd.read_csv(path, nrows=0).columns
    if set(ESM_COLUMNS) <= set(header):
        return convert_esm_station_list(path.read_text())
    df = pd.read_csv(
        path, dtype={"network": str, "station": str, "vs30_source": str}, keep_default_na=False
    )
    required = ("network", "station", "vs30", "vs30_measured")
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Vs30 table {path} is missing column(s): {', '.join(missing)}")
    for col, default in {
        "vs30_source": "",
        "station_latitude": "",  # empty -> NaN below
        "station_longitude": "",
    }.items():
        if col not in df.columns:
            df[col] = default
    for col in ("network", "station", "vs30_source"):
        df[col] = df[col].astype(str).str.strip()
    for col in ("network", "station"):
        if (df[col] == "").any():
            raise ValueError(f"Vs30 table {path}: empty '{col}' value(s)")
    for col in ("vs30", "station_latitude", "station_longitude"):
        values = pd.to_numeric(df[col].replace("", math.nan), errors="coerce")
        bad = values.isna() & (df[col].astype(str).str.strip() != "")
        if bad.any():
            raise ValueError(f"Vs30 table {path}: invalid '{col}' for {', '.join(_ids(df[bad]))}")
        df[col] = values
    measured = df["vs30_measured"].map(_parse_bool)
    if measured.isna().any():
        rows = ", ".join(_ids(df[measured.isna()]))
        raise ValueError(f"Vs30 table {path}: 'vs30_measured' must be true/false for {rows}")
    df["vs30_measured"] = measured.astype(bool)
    dupes = df.duplicated(["network", "station"], keep=False)
    if dupes.any():
        rows = ", ".join(sorted(set(_ids(df[dupes]))))
        raise ValueError(f"Vs30 table {path}: duplicate entries for {rows}")
    return df[list(VS30_TABLE_COLUMNS)].reset_index(drop=True)


def vs30_sites(table: pd.DataFrame) -> dict[tuple[str, str], SiteInfo]:
    """(network, station) -> `SiteInfo` for a table in `VS30_TABLE_COLUMNS` layout."""
    return {
        (r.network, r.station): SiteInfo(
            vs30=_float(r.vs30),
            vs30_source=r.vs30_source,
            vs30_measured=bool(r.vs30_measured),
            latitude=_float(r.station_latitude),
            longitude=_float(r.station_longitude),
        )
        for r in table.itertuples(index=False)
    }


def resolve_vs30_sites(
    vs30_table: Path | None, workdir: Path, url: str = ESM_STATION_LIST_URL
) -> dict[tuple[str, str], SiteInfo]:
    """The station Vs30 used by a run.

    With `vs30_table`, that file (errors are raised). Otherwise the ESM list
    is downloaded and saved to `workdir / ESM_CACHE_NAME`. If the download
    fails, the copy saved by an earlier run is used, with a warning; with no
    copy either, the mapping is empty and every Vs30 is NaN.
    """
    if vs30_table is not None:
        table = read_vs30_table(vs30_table)
        logger.info("Vs30: %d station(s) from %s", len(table), vs30_table)
        return vs30_sites(table)
    cache = Path(workdir) / ESM_CACHE_NAME
    try:
        table = fetch_esm_station_list(url)
    except Exception as exc:  # network errors, HTTP errors, unexpected content
        if cache.is_file():
            logger.warning("Vs30: ESM download failed (%s); using %s", exc, cache)
            return vs30_sites(read_vs30_table(cache))
        logger.warning("Vs30: ESM download failed (%s); Vs30 will be NaN", exc)
        return {}
    cache.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(cache, index=False)
    logger.info("Vs30: %d station(s) from the ESM station list, saved to %s", len(table), cache)
    return vs30_sites(table)


def _float(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return math.nan
