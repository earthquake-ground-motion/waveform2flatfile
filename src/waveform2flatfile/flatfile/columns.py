"""Flatfile column specification.

Column order follows the project specification: identifiers, event metadata,
station metadata, site, distances, scalar IMs, then spectral columns, the
processing columns and the processed waveform path. See
`waveform2flatfile.flatfile` for what each column holds.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

METADATA_COLUMNS: tuple[str, ...] = (
    "wfid",
    "event_id",
    "event_time",
    "event_longitude",
    "event_latitude",
    "hypocentral_depth",
    "preferred_magnitude",
    "magnitude_type",
    "magnitude_agency",
    "site_id",
    "network",
    "station",
    "location",
    "channel",
    "station_longitude",
    "station_latitude",
    "station_elevation",
    "sensor_depth",
    "vs30",
    "vs30_source",
    "vs30_measured",
    "repi",
    "rhypo",
)
"""Event, station, site and distance columns, in order."""

QUALITY_COLUMNS: tuple[str, ...] = (
    "n_components",
    "lowcut_EW",
    "highcut_EW",
    "lowcut_NS",
    "highcut_NS",
    "lowcut_Z",
    "highcut_Z",
    "vertical_snr_ok",
    "usable_fmin",
    "usable_fmax",
    "snr_window",
)
"""Processing columns (corner frequencies, usable band, flags), in order."""


WAVEFORM_PATH_COLUMN = "processed_waveform"
"""Path of the record's processed miniSEED file, relative to the flatfile's folder.

In the flatfile only when processed records are exported; required in the
records CSV of a `local_mseed` source.
"""


def format_value(value: float) -> str:
    """Format a frequency or period for a column name: 4 significant digits,
    always with a decimal point (0.01 -> '0.01', 100 -> '100.0')."""
    text = f"{value:.4g}"
    if "." not in text and "e" not in text:
        text += ".0"
    return text


def spectral_columns(prefix: str, values: Iterable[float]) -> list[str]:
    """E.g. `spectral_columns('Sd', [0.01, 1])` -> `['Sd(0.01)', 'Sd(1.0)']`."""
    names = [f"{prefix}({format_value(v)})" for v in values]
    if len(set(names)) != len(names):
        raise ValueError(f"{prefix}: grid values collide after rounding to 4 significant digits")
    return names


def build_columns(
    im_columns: Sequence[str],
    include_quality_columns: bool = True,
    include_waveform_path: bool = False,
) -> list[str]:
    """Full ordered column list: metadata, IM columns, quality columns, then
    the processed waveform path.

    Raises `ValueError` if two columns have the same name.
    """
    cols = list(METADATA_COLUMNS) + list(im_columns)
    if include_quality_columns:
        cols += list(QUALITY_COLUMNS)
    if include_waveform_path:
        cols.append(WAVEFORM_PATH_COLUMN)
    if len(set(cols)) != len(cols):
        raise ValueError("duplicate flatfile column names")
    return cols
